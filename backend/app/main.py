"""FastAPI app: JSON API under /api and, when built, the React dashboard at /."""

from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from .config import Settings  # noqa: E402
from .db import Database  # noqa: E402
from .models import BrandVoice, GeneratedContent  # noqa: E402
from .service import ContentService, WorkflowError  # noqa: E402
from .shopify import DemoStore, ShopifyError, ShopifyStore  # noqa: E402
from .writer import DemoWriter, OpenAIWriter  # noqa: E402


class Ids(BaseModel):
    product_ids: list[str]


def build_service(settings: Settings) -> ContentService:
    store = (ShopifyStore(settings.shopify_domain, settings.shopify_token, settings.shopify_api_version)
             if settings.store_mode == "shopify" else DemoStore())
    writer = (OpenAIWriter(settings.openai_api_key, settings.openai_model)
              if settings.writer_mode == "openai" else DemoWriter())
    return ContentService(Database(settings.db_path), store, writer, settings.concurrency, settings.max_retries)


def create_app(service: ContentService | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    svc = service or build_service(settings)

    @asynccontextmanager
    async def lifespan(_app):
        if not svc.db.products():  # first run: pull the catalogue
            try:
                await svc.sync()
            except ShopifyError as e:
                print(f"Initial sync failed: {e}")
        yield

    app = FastAPI(title="AI Product Content Generator for Shopify", version="1.0.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])

    async def guarded(coro):
        try:
            return await coro
        except WorkflowError as e:
            raise HTTPException(400, str(e))
        except ShopifyError as e:
            raise HTTPException(502, str(e))

    def guarded_sync(fn, *args):
        try:
            return fn(*args)
        except WorkflowError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/health")
    def health():
        return {"status": "ok", "store": svc.store.mode, "writer": svc.writer.mode,
                "model": getattr(svc.writer, "model", None)}

    @app.get("/api/products")
    def products():
        drafts = svc.db.drafts()
        return [{"product": p, "draft": drafts.get(p.id)} for p in svc.db.products()]

    @app.post("/api/sync")
    async def sync():
        return {"synced": await guarded(svc.sync())}

    @app.post("/api/generate")
    async def generate(body: Ids):
        return await guarded(svc.generate(body.product_ids))

    @app.put("/api/drafts/{product_id:path}")
    def edit(product_id: str, content: GeneratedContent):
        return guarded_sync(svc.edit, product_id, content)

    @app.post("/api/approve")
    def approve(body: Ids):
        out = []
        for pid in body.product_ids:
            try:
                out.append({"product_id": pid, "result": "approved", "draft": svc.approve(pid)})
            except WorkflowError as e:
                out.append({"product_id": pid, "result": "error", "reason": str(e)})
        return out

    @app.post("/api/reject")
    def reject(body: Ids):
        return [guarded_sync(svc.reject, pid) for pid in body.product_ids]

    @app.post("/api/publish")
    async def publish(body: Ids):
        return await guarded(svc.publish(body.product_ids))

    @app.post("/api/rollback/{product_id:path}")
    async def rollback(product_id: str):
        return await guarded(svc.rollback(product_id))

    @app.get("/api/brand-voice")
    def get_voice():
        return svc.db.brand_voice()

    @app.put("/api/brand-voice")
    def put_voice(voice: BrandVoice):
        svc.db.save_brand_voice(voice)
        return voice

    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")
    return app


app = create_app()
