import asyncio

import pytest

from app.models import DraftStatus
from app.service import WorkflowError
from app.shopify import ShopifyError

from conftest import good_content

JACKET = "gid://shopify/Product/1001"
MUG = "gid://shopify/Product/1002"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def synced(service):
    run(service.sync())
    return service


def test_sync_loads_catalogue(synced):
    assert len(synced.db.products()) == 8


def test_generate_creates_drafts_for_review(synced):
    drafts = run(synced.generate([JACKET, MUG]))
    assert [d.status for d in drafts] == [DraftStatus.needs_review] * 2
    assert drafts[0].original.description_html == "<p>Leather jacket. Black. Zip front.</p>"


def test_unknown_product_is_rejected(synced):
    with pytest.raises(WorkflowError):
        run(synced.generate(["gid://shopify/Product/404"]))


def test_nothing_is_published_without_approval(synced, store):
    run(synced.generate([JACKET]))
    result = run(synced.publish([JACKET]))
    assert result == [{"product_id": JACKET, "result": "skipped", "reason": "not approved"}]
    assert store.updates == []


def test_approve_then_publish_updates_store(synced, store):
    run(synced.generate([JACKET]))
    synced.approve(JACKET)
    assert run(synced.publish([JACKET]))[0]["result"] == "published"
    assert store.updates[0]["id"] == JACKET
    assert synced.db.draft(JACKET).status == DraftStatus.published
    assert synced.db.product(JACKET).description_html == store.updates[0]["descriptionHtml"]  # re-synced


def test_publish_is_idempotent(synced, store):
    run(synced.generate([JACKET]))
    synced.approve(JACKET)
    run(synced.publish([JACKET]))
    again = run(synced.publish([JACKET]))
    assert again[0] == {"product_id": JACKET, "result": "skipped", "reason": "already published"}
    assert len(store.updates) == 1


def test_draft_with_errors_cannot_be_approved(synced):
    run(synced.generate([JACKET]))
    synced.edit(JACKET, good_content(seo_title="x" * 80))
    with pytest.raises(WorkflowError, match="Fix the errors"):
        synced.approve(JACKET)


def test_edit_resets_approval(synced):
    run(synced.generate([JACKET]))
    synced.approve(JACKET)
    draft = synced.edit(JACKET, good_content())
    assert draft.status == DraftStatus.needs_review


def test_store_error_is_reported_per_product(synced, store, monkeypatch):
    run(synced.generate([JACKET, MUG]))
    synced.approve(JACKET)
    synced.approve(MUG)
    real = store.update_product

    async def flaky(pid, content):
        if pid == JACKET:
            raise ShopifyError("title: is too long")
        await real(pid, content)

    monkeypatch.setattr(store, "update_product", flaky)
    results = {r["product_id"]: r for r in run(synced.publish([JACKET, MUG]))}
    assert results[JACKET]["result"] == "error" and "too long" in results[JACKET]["reason"]
    assert results[MUG]["result"] == "published"
    assert synced.db.draft(JACKET).status == DraftStatus.approved


def test_rollback_restores_original(synced, store):
    run(synced.generate([JACKET]))
    synced.approve(JACKET)
    run(synced.publish([JACKET]))
    run(synced.rollback(JACKET))
    assert store.products[JACKET].description_html == "<p>Leather jacket. Black. Zip front.</p>"
    assert synced.db.draft(JACKET).status == DraftStatus.approved


def test_regenerating_after_publish_keeps_the_true_original(synced, store):
    run(synced.generate([JACKET]))
    synced.approve(JACKET)
    run(synced.publish([JACKET]))
    run(synced.generate([JACKET]))  # new draft, product copy is now the AI version
    assert synced.db.draft(JACKET).original.description_html == "<p>Leather jacket. Black. Zip front.</p>"


def test_failed_generation_is_saved_as_failed(db, store):
    from app.service import ContentService

    class Broken:
        mode = "test"

        async def write(self, product, voice):
            raise RuntimeError("quota exceeded")

    svc = ContentService(db, store, Broken(), retries=1, retry_delay=0)
    run(svc.sync())
    draft = run(svc.generate([JACKET]))[0]
    assert draft.status == DraftStatus.failed and "quota exceeded" in draft.error
    with pytest.raises(WorkflowError, match="generation failed"):
        svc.approve(JACKET)


def test_rollback_requires_published(synced):
    run(synced.generate([JACKET]))
    with pytest.raises(WorkflowError):
        run(synced.rollback(JACKET))
