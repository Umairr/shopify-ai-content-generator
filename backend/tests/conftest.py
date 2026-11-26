import os
import tempfile

# app.main builds a default app on import; keep its database out of the project folder
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "import.db"))
for var in ("OPENAI_API_KEY", "SHOPIFY_STORE_DOMAIN", "SHOPIFY_ACCESS_TOKEN"):
    os.environ.pop(var, None)

import pytest  # noqa: E402

from app.db import Database  # noqa: E402
from app.models import GeneratedContent, Product  # noqa: E402
from app.service import ContentService  # noqa: E402
from app.shopify import DemoStore  # noqa: E402
from app.writer import DemoWriter  # noqa: E402


@pytest.fixture
def db(tmp_path):
    return Database(str(tmp_path / "test.db"))


@pytest.fixture
def store():
    return DemoStore()


@pytest.fixture
def service(db, store):
    return ContentService(db, store, DemoWriter(), concurrency=3, retries=2, retry_delay=0)


@pytest.fixture
def product():
    return Product(id="gid://shopify/Product/1", title="Classic Leather Jacket", product_type="Jackets",
                   vendor="Northline", description_html="<p>Black leather. Zip front.</p>", tags=["leather"])


def good_content(**overrides) -> GeneratedContent:
    data = dict(
        title="Classic Leather Jacket in Black",
        description_html="<p>" + "Soft black leather with a clean zip front that works with jeans or chinos. " * 6 + "</p>"
                         "<ul><li>Black leather</li><li>Zip front</li></ul>",
        seo_title="Classic Leather Jacket in Black | Northline",
        seo_description="A black leather jacket with a clean zip front. Easy to style for every day, made to last for years.",
        tags=["leather jacket", "black", "outerwear"],
        image_alt="Black classic leather jacket with zip front",
    )
    data.update(overrides)
    return GeneratedContent(**data)
