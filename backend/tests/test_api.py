import pytest
from fastapi.testclient import TestClient

from app.main import create_app

JACKET = "gid://shopify/Product/1001"


@pytest.fixture
def client(service):
    with TestClient(create_app(service=service)) as c:
        yield c


def test_health_reports_demo_modes(client):
    assert client.get("/api/health").json() == {"status": "ok", "store": "demo", "writer": "demo", "model": None}


def test_full_review_flow(client):
    assert len(client.get("/api/products").json()) == 8  # synced on startup

    drafts = client.post("/api/generate", json={"product_ids": [JACKET]}).json()
    assert drafts[0]["status"] == "needs_review"

    edited = dict(drafts[0]["content"], title="Classic Leather Biker Jacket, Black")
    assert client.put(f"/api/drafts/{JACKET}", json=edited).json()["content"]["title"] == edited["title"]

    assert client.post("/api/approve", json={"product_ids": [JACKET]}).json()[0]["result"] == "approved"
    assert client.post("/api/publish", json={"product_ids": [JACKET]}).json()[0]["result"] == "published"

    row = next(r for r in client.get("/api/products").json() if r["product"]["id"] == JACKET)
    assert row["product"]["title"] == "Classic Leather Biker Jacket, Black"
    assert row["draft"]["status"] == "published"

    assert client.post(f"/api/rollback/{JACKET}").json()["status"] == "approved"


def test_approve_reports_errors_per_product(client):
    client.post("/api/generate", json={"product_ids": [JACKET]})
    bad = client.post("/api/approve", json={"product_ids": [JACKET, "gid://shopify/Product/404"]}).json()
    assert bad[0]["result"] == "approved" and bad[1]["result"] == "error"


def test_unknown_product_returns_400(client):
    assert client.post("/api/generate", json={"product_ids": ["nope"]}).status_code == 400


def test_brand_voice_round_trip(client):
    voice = client.get("/api/brand-voice").json()
    voice["tone"] = "playful"
    client.put("/api/brand-voice", json=voice)
    assert client.get("/api/brand-voice").json()["tone"] == "playful"
