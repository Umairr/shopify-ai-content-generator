"""Store access. ShopifyStore talks to the Shopify Admin GraphQL API; DemoStore is an
in-memory catalogue so the app can be demoed without a store."""

import asyncio
import json
from pathlib import Path
from typing import Protocol

import httpx

from .models import GeneratedContent, Product

PRODUCTS_QUERY = """
query Products($first: Int!, $after: String) {
  products(first: $first, after: $after, sortKey: TITLE) {
    pageInfo { hasNextPage endCursor }
    nodes {
      id title handle descriptionHtml productType vendor tags
      seo { title description }
      featuredMedia { preview { image { url altText } } }
      variants(first: 1) { nodes { price } }
    }
  }
}
"""

PRODUCT_UPDATE = """
mutation UpdateProduct($product: ProductUpdateInput!) {
  productUpdate(product: $product) {
    product { id }
    userErrors { field message }
  }
}
"""


class ShopifyError(RuntimeError):
    pass


class Store(Protocol):
    mode: str

    async def list_products(self, limit: int = 250) -> list[Product]: ...

    async def update_product(self, product_id: str, content: GeneratedContent | Product) -> None: ...


def _to_product(node: dict) -> Product:
    image = ((node.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}
    variants = (node.get("variants") or {}).get("nodes") or []
    seo = node.get("seo") or {}
    return Product(
        id=node["id"], title=node["title"], handle=node.get("handle", ""),
        description_html=node.get("descriptionHtml") or "", product_type=node.get("productType") or "",
        vendor=node.get("vendor") or "", tags=node.get("tags") or [],
        price=variants[0]["price"] if variants else None,
        image_url=image.get("url"), image_alt=image.get("altText"),
        seo_title=seo.get("title"), seo_description=seo.get("description"),
    )


def update_input(product_id: str, content: GeneratedContent | Product) -> dict:
    """The ProductUpdateInput for a generated draft, or for an original (rollback)."""
    return {
        "id": product_id,
        "title": content.title,
        "descriptionHtml": content.description_html,
        "seo": {"title": content.seo_title or "", "description": content.seo_description or ""},
        "tags": content.tags,
    }


class ShopifyStore:
    mode = "shopify"

    def __init__(self, domain: str, token: str, api_version: str = "2025-10",
                 transport: httpx.AsyncBaseTransport | None = None, max_retries: int = 4):
        domain = domain.replace("https://", "").strip("/")
        self.url = f"https://{domain}/admin/api/{api_version}/graphql.json"
        self.headers = {"X-Shopify-Access-Token": token, "Content-Type": "application/json"}
        self.transport = transport
        self.max_retries = max_retries

    async def _graphql(self, query: str, variables: dict) -> dict:
        async with httpx.AsyncClient(transport=self.transport, timeout=30) as client:
            for attempt in range(self.max_retries):
                r = await client.post(self.url, headers=self.headers, json={"query": query, "variables": variables})
                if r.status_code == 429 or r.status_code >= 500:
                    await asyncio.sleep(2 ** attempt * 0.5)
                    continue
                if r.status_code >= 400:
                    raise ShopifyError(f"Shopify returned HTTP {r.status_code}: {r.text[:200]}")
                body = r.json()
                errors = body.get("errors") or []
                if any((e.get("extensions") or {}).get("code") == "THROTTLED" for e in errors):
                    await asyncio.sleep(2 ** attempt * 0.5)  # GraphQL cost limit: back off and retry
                    continue
                if errors:
                    raise ShopifyError("; ".join(e.get("message", "unknown error") for e in errors))
                return body["data"]
        raise ShopifyError("Shopify kept rate-limiting the request; try again in a minute")

    async def list_products(self, limit: int = 250) -> list[Product]:
        products, after = [], None
        while len(products) < limit:
            data = await self._graphql(PRODUCTS_QUERY, {"first": min(50, limit - len(products)), "after": after})
            page = data["products"]
            products += [_to_product(n) for n in page["nodes"]]
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]
        return products

    async def update_product(self, product_id: str, content: GeneratedContent | Product) -> None:
        data = await self._graphql(PRODUCT_UPDATE, {"product": update_input(product_id, content)})
        errors = data["productUpdate"]["userErrors"]
        if errors:
            raise ShopifyError("; ".join(f"{'.'.join(e.get('field') or [])}: {e['message']}" for e in errors))


class DemoStore:
    """Sample catalogue kept in memory. Publishing changes it, so a demo shows real before/after."""
    mode = "demo"

    def __init__(self, path: Path | None = None):
        path = path or Path(__file__).with_name("sample_products.json")
        self.products = {p["id"]: Product(**p) for p in json.loads(path.read_text())}
        self.updates: list[dict] = []

    async def list_products(self, limit: int = 250) -> list[Product]:
        return list(self.products.values())[:limit]

    async def update_product(self, product_id: str, content: GeneratedContent | Product) -> None:
        if product_id not in self.products:
            raise ShopifyError(f"Product {product_id} not found")
        payload = update_input(product_id, content)
        self.updates.append(payload)
        p = self.products[product_id]
        self.products[product_id] = p.model_copy(update={
            "title": payload["title"], "description_html": payload["descriptionHtml"],
            "seo_title": payload["seo"]["title"], "seo_description": payload["seo"]["description"],
            "tags": payload["tags"],
        })
