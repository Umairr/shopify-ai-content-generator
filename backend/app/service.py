"""The workflow: sync -> generate drafts -> review (edit / approve / reject) -> publish -> rollback.

It's a fixed pipeline, not an autonomous agent: the LLM only writes copy, and nothing reaches the
store without a human approving it. Publishing is idempotent (the same approved draft is never
written twice) and the original product copy is kept so any publish can be rolled back."""

import hashlib

from .db import Database
from .models import Draft, DraftStatus, GeneratedContent, Product
from .quality import check
from .shopify import ShopifyError, Store
from .writer import Writer, generate_many


class WorkflowError(ValueError):
    pass


def content_hash(content: GeneratedContent) -> str:
    return hashlib.sha256(content.model_dump_json().encode()).hexdigest()


class ContentService:
    def __init__(self, db: Database, store: Store, writer: Writer, concurrency: int = 5, retries: int = 3,
                 retry_delay: float = 1.0):
        self.db, self.store, self.writer = db, store, writer
        self.concurrency, self.retries, self.retry_delay = concurrency, retries, retry_delay

    async def sync(self) -> int:
        products = await self.store.list_products()
        self.db.save_products(products)
        return len(products)

    def _require_product(self, product_id: str) -> Product:
        product = self.db.product(product_id)
        if not product:
            raise WorkflowError(f"Unknown product {product_id}")
        return product

    def _require_draft(self, product_id: str) -> Draft:
        draft = self.db.draft(product_id)
        if not draft:
            raise WorkflowError(f"No draft for {product_id}")
        return draft

    async def generate(self, product_ids: list[str]) -> list[Draft]:
        products = [self._require_product(pid) for pid in product_ids]
        voice = self.db.brand_voice()
        results = await generate_many(self.writer, products, voice, self.concurrency, self.retries, self.retry_delay)
        drafts = []
        for product, content, error in results:
            previous = self.db.draft(product.id)
            # keep the copy from before the FIRST publish, so rollback always restores the merchant's original
            original = previous.original if previous and previous.original else product
            if content is None:
                draft = Draft(product_id=product.id, status=DraftStatus.failed, original=original, error=error)
            else:
                draft = Draft(product_id=product.id, status=DraftStatus.needs_review, content=content,
                              original=original, issues=check(content, product, voice),
                              published_hash=previous.published_hash if previous else None)
            drafts.append(self.db.save_draft(draft))
        return drafts

    def edit(self, product_id: str, content: GeneratedContent) -> Draft:
        draft = self._require_draft(product_id)
        product = self._require_product(product_id)
        draft.content = content
        draft.issues = check(content, product, self.db.brand_voice())
        draft.status = DraftStatus.needs_review  # any edit needs a fresh approval
        return self.db.save_draft(draft)

    def approve(self, product_id: str) -> Draft:
        draft = self._require_draft(product_id)
        if draft.content is None:
            raise WorkflowError("Nothing to approve: generation failed")
        if draft.has_errors:
            raise WorkflowError("Fix the errors before approving")
        draft.status = DraftStatus.approved
        return self.db.save_draft(draft)

    def reject(self, product_id: str) -> Draft:
        draft = self._require_draft(product_id)
        draft.status = DraftStatus.rejected
        return self.db.save_draft(draft)

    async def publish(self, product_ids: list[str]) -> list[dict]:
        """Publish approved drafts one by one. Safe to call twice: unchanged drafts are skipped."""
        results = []
        for pid in product_ids:
            draft = self.db.draft(pid)
            if not draft or draft.status not in (DraftStatus.approved, DraftStatus.published):
                results.append({"product_id": pid, "result": "skipped", "reason": "not approved"})
                continue
            digest = content_hash(draft.content)
            if draft.published_hash == digest:
                results.append({"product_id": pid, "result": "skipped", "reason": "already published"})
                continue
            try:
                await self.store.update_product(pid, draft.content)
            except ShopifyError as e:
                results.append({"product_id": pid, "result": "error", "reason": str(e)})
                continue
            draft.status, draft.published_hash = DraftStatus.published, digest
            self.db.save_draft(draft)
            results.append({"product_id": pid, "result": "published"})
        if any(r["result"] == "published" for r in results):
            await self.sync()
        return results

    async def rollback(self, product_id: str) -> Draft:
        draft = self._require_draft(product_id)
        if draft.status != DraftStatus.published or not draft.original:
            raise WorkflowError("Only published drafts can be rolled back")
        await self.store.update_product(product_id, draft.original)
        draft.status, draft.published_hash = DraftStatus.approved, None
        self.db.save_draft(draft)
        await self.sync()
        return draft
