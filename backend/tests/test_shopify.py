import asyncio
import json

import httpx
import pytest

from app.shopify import ShopifyError, ShopifyStore

from conftest import good_content


def node(i):
    return {"id": f"gid://shopify/Product/{i}", "title": f"Item {i}", "handle": f"item-{i}",
            "descriptionHtml": "<p>x</p>", "productType": "T", "vendor": "V", "tags": ["a"],
            "seo": {"title": None, "description": None},
            "featuredMedia": {"preview": {"image": {"url": f"https://cdn/{i}.jpg", "altText": None}}},
            "variants": {"nodes": [{"price": "10.00"}]}}


def make_store(handler):
    return ShopifyStore("demo-shop.myshopify.com", "shpat_test", "2025-10",
                        transport=httpx.MockTransport(handler), max_retries=3)


def test_list_products_paginates_and_maps_fields(monkeypatch):
    monkeypatch.setattr("app.shopify.asyncio.sleep", _no_sleep)
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body["variables"])
        assert request.headers["X-Shopify-Access-Token"] == "shpat_test"
        assert request.url.path == "/admin/api/2025-10/graphql.json"
        page2 = body["variables"]["after"] == "c1"
        return httpx.Response(200, json={"data": {"products": {
            "pageInfo": {"hasNextPage": not page2, "endCursor": "c1"},
            "nodes": [node(3)] if page2 else [node(1), node(2)]}}})

    products = asyncio.run(make_store(handler).list_products())
    assert [p.id for p in products] == [f"gid://shopify/Product/{i}" for i in (1, 2, 3)]
    assert products[0].image_url == "https://cdn/1.jpg" and products[0].price == "10.00"
    assert seen[1]["after"] == "c1"


def test_update_sends_product_update_input():
    captured = {}

    def handler(request):
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"data": {"productUpdate": {"product": {"id": "x"}, "userErrors": []}}})

    asyncio.run(make_store(handler).update_product("gid://shopify/Product/1", good_content()))
    assert "productUpdate(product: $product)" in captured["query"]
    p = captured["variables"]["product"]
    assert p["id"] == "gid://shopify/Product/1"
    assert p["seo"] == {"title": good_content().seo_title, "description": good_content().seo_description}
    assert p["tags"] == good_content().tags and p["descriptionHtml"].startswith("<p>")


def test_user_errors_raise():
    def handler(request):
        return httpx.Response(200, json={"data": {"productUpdate": {
            "product": None, "userErrors": [{"field": ["product", "title"], "message": "is too long"}]}}})

    with pytest.raises(ShopifyError, match="product.title: is too long"):
        asyncio.run(make_store(handler).update_product("gid://shopify/Product/1", good_content()))


async def _no_sleep(_):
    return None


def test_throttled_requests_are_retried(monkeypatch):
    monkeypatch.setattr("app.shopify.asyncio.sleep", _no_sleep)
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, json={"errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}]})
        if calls["n"] == 2:
            return httpx.Response(429)
        return httpx.Response(200, json={"data": {"productUpdate": {"product": {"id": "x"}, "userErrors": []}}})

    asyncio.run(make_store(handler).update_product("gid://shopify/Product/1", good_content()))
    assert calls["n"] == 3


def test_gives_up_after_max_retries(monkeypatch):
    monkeypatch.setattr("app.shopify.asyncio.sleep", _no_sleep)
    with pytest.raises(ShopifyError, match="rate-limiting"):
        asyncio.run(make_store(lambda r: httpx.Response(429)).list_products())


def test_auth_error_is_not_retried():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(401, text="Invalid API key or access token")

    with pytest.raises(ShopifyError, match="HTTP 401"):
        asyncio.run(make_store(handler).list_products())
    assert calls["n"] == 1
