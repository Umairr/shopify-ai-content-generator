"""Settings from environment variables (.env is loaded in main.py).

Demo mode is automatic: without SHOPIFY_STORE_DOMAIN + SHOPIFY_ACCESS_TOKEN the app uses a
built-in sample catalogue, and without OPENAI_API_KEY it uses a template writer instead of an LLM.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    shopify_domain: str = field(default_factory=lambda: os.getenv("SHOPIFY_STORE_DOMAIN", "").strip())
    shopify_token: str = field(default_factory=lambda: os.getenv("SHOPIFY_ACCESS_TOKEN", "").strip())
    shopify_api_version: str = field(default_factory=lambda: os.getenv("SHOPIFY_API_VERSION", "2025-10"))
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", "").strip())
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-5.4-mini"))
    db_path: str = field(default_factory=lambda: os.getenv("DB_PATH", str(BASE_DIR / "data" / "content.db")))
    concurrency: int = field(default_factory=lambda: int(os.getenv("GENERATION_CONCURRENCY", "5")))
    max_retries: int = field(default_factory=lambda: int(os.getenv("GENERATION_RETRIES", "3")))

    @property
    def store_mode(self) -> str:
        return "shopify" if self.shopify_domain and self.shopify_token else "demo"

    @property
    def writer_mode(self) -> str:
        return "openai" if self.openai_api_key else "demo"
