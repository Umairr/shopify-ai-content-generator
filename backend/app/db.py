"""SQLite storage for synced products, drafts and brand-voice settings."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .models import BrandVoice, Draft, Product


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._memory = sqlite3.connect(":memory:", check_same_thread=False) if path == ":memory:" else None
        self.init()

    @contextmanager
    def conn(self):
        c = self._memory or sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            if not self._memory:
                c.close()

    def init(self) -> None:
        with self.conn() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS products (id TEXT PRIMARY KEY, data TEXT NOT NULL, synced_at TEXT);
                CREATE TABLE IF NOT EXISTS drafts (product_id TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at TEXT);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)

    # products
    def save_products(self, products: list[Product]) -> None:
        with self.conn() as c:
            c.executemany("INSERT OR REPLACE INTO products (id, data, synced_at) VALUES (?, ?, ?)",
                          [(p.id, p.model_dump_json(), now()) for p in products])

    def products(self) -> list[Product]:
        with self.conn() as c:
            rows = c.execute("SELECT data FROM products").fetchall()
        return sorted((Product.model_validate_json(r["data"]) for r in rows), key=lambda p: p.title)

    def product(self, product_id: str) -> Product | None:
        with self.conn() as c:
            row = c.execute("SELECT data FROM products WHERE id = ?", (product_id,)).fetchone()
        return Product.model_validate_json(row["data"]) if row else None

    # drafts
    def save_draft(self, draft: Draft) -> Draft:
        draft.updated_at = now()
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO drafts (product_id, data, updated_at) VALUES (?, ?, ?)",
                      (draft.product_id, draft.model_dump_json(), draft.updated_at))
        return draft

    def draft(self, product_id: str) -> Draft | None:
        with self.conn() as c:
            row = c.execute("SELECT data FROM drafts WHERE product_id = ?", (product_id,)).fetchone()
        return Draft.model_validate_json(row["data"]) if row else None

    def drafts(self) -> dict[str, Draft]:
        with self.conn() as c:
            rows = c.execute("SELECT data FROM drafts").fetchall()
        return {d.product_id: d for d in (Draft.model_validate_json(r["data"]) for r in rows)}

    # settings
    def brand_voice(self) -> BrandVoice:
        with self.conn() as c:
            row = c.execute("SELECT value FROM settings WHERE key = 'brand_voice'").fetchone()
        return BrandVoice.model_validate(json.loads(row["value"])) if row else BrandVoice()

    def save_brand_voice(self, voice: BrandVoice) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('brand_voice', ?)", (voice.model_dump_json(),))
