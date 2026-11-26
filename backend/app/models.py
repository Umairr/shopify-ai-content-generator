"""Data shapes shared by the store client, the writer, the checks and the API."""

from enum import Enum

from pydantic import BaseModel, Field


class Product(BaseModel):
    id: str
    title: str
    handle: str = ""
    description_html: str = ""
    product_type: str = ""
    vendor: str = ""
    tags: list[str] = Field(default_factory=list)
    price: str | None = None
    image_url: str | None = None
    image_alt: str | None = None
    seo_title: str | None = None
    seo_description: str | None = None


class GeneratedContent(BaseModel):
    """What the LLM must return. Field descriptions double as instructions."""
    title: str = Field(description="Product title, clear and specific, under 70 characters")
    description_html: str = Field(
        description="Product description as simple HTML using only <p>, <ul>, <li>, <strong>, <em>, <h3>. 80-250 words."
    )
    seo_title: str = Field(description="SEO title tag, 30-60 characters, includes the main keyword")
    seo_description: str = Field(description="Meta description, 70-160 characters, with a reason to click")
    tags: list[str] = Field(description="3-10 short, lowercase search tags")
    image_alt: str = Field(description="Alt text for the main product image, under 125 characters")


class BrandVoice(BaseModel):
    brand_name: str = "Our store"
    tone: str = "friendly, confident and clear"
    audience: str = "online shoppers"
    language: str = "English"
    banned_words: list[str] = Field(default_factory=lambda: ["cheap", "best in the world", "guaranteed"])
    extra_rules: str = ""


class Severity(str, Enum):
    error = "error"
    warning = "warning"


class Issue(BaseModel):
    field: str
    severity: Severity
    message: str


class DraftStatus(str, Enum):
    needs_review = "needs_review"
    approved = "approved"
    rejected = "rejected"
    published = "published"
    failed = "failed"


class Draft(BaseModel):
    product_id: str
    status: DraftStatus
    content: GeneratedContent | None = None
    original: Product | None = None
    issues: list[Issue] = Field(default_factory=list)
    error: str | None = None
    published_hash: str | None = None
    updated_at: str | None = None

    @property
    def has_errors(self) -> bool:
        return any(i.severity == Severity.error for i in self.issues)
