"""Writers turn a product into GeneratedContent.

OpenAIWriter uses structured output (a Pydantic schema) and, when the product has an image,
sends it to the vision model. DemoWriter fills a template so the app works with no API key.
generate_many() runs a batch with a concurrency limit and retries with exponential backoff."""

import asyncio
import html
import re
from typing import Protocol

from .models import BrandVoice, GeneratedContent, Product
from .quality import html_to_text


class Writer(Protocol):
    mode: str

    async def write(self, product: Product, voice: BrandVoice) -> GeneratedContent: ...


SYSTEM_PROMPT = """You write product copy for {brand}, a Shopify store.
Tone: {tone}. Audience: {audience}. Language: {language}.

Rules:
- Use ONLY facts from the product data and the image. Never invent materials, sizes, certifications,
  awards, prices or guarantees. If a detail is unknown, leave it out.
- No placeholders like [Brand] and no lorem ipsum.
- Never use these words: {banned}.
- Description HTML may only use <p>, <ul>, <li>, <strong>, <em>, <h3>.
{extra}"""


def product_prompt(p: Product) -> str:
    text, _ = html_to_text(p.description_html)
    return "\n".join([
        f"Title: {p.title}",
        f"Type: {p.product_type or 'unknown'}",
        f"Vendor: {p.vendor or 'unknown'}",
        f"Price: {p.price or 'unknown'}",
        f"Existing tags: {', '.join(p.tags) or 'none'}",
        f"Existing description: {text or 'none'}",
    ])


class OpenAIWriter:
    mode = "openai"

    def __init__(self, api_key: str, model: str, client=None):
        if client is None:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=api_key)
        self.client, self.model = client, model

    async def write(self, product: Product, voice: BrandVoice) -> GeneratedContent:
        system = SYSTEM_PROMPT.format(
            brand=voice.brand_name, tone=voice.tone, audience=voice.audience, language=voice.language,
            banned=", ".join(voice.banned_words) or "none", extra=voice.extra_rules,
        )
        content = [{"type": "input_text", "text": product_prompt(product)}]
        if product.image_url:
            content.append({"type": "input_image", "image_url": product.image_url})
        response = await self.client.responses.parse(
            model=self.model,
            input=[{"role": "system", "content": system}, {"role": "user", "content": content}],
            text_format=GeneratedContent,
        )
        if response.output_parsed is None:
            raise ValueError("Model returned no parsable content")
        return response.output_parsed


def _clean_tags(tags: list[str]) -> list[str]:
    out = []
    for t in tags:
        t = re.sub(r"\s+", " ", t.strip().lower())
        if t and t not in out:
            out.append(t)
    return out


class DemoWriter:
    """Template copy from the product's own fields. Clearly labelled as demo in the UI."""
    mode = "demo"

    async def write(self, product: Product, voice: BrandVoice) -> GeneratedContent:
        await asyncio.sleep(0.05)  # feel like a network call in the UI
        title = product.title.strip()
        kind = (product.product_type or "product").lower()
        facts = [f.strip().rstrip(".") for f in re.split(r"[.,]", html_to_text(product.description_html)[0]) if f.strip()]
        bullets = "".join(f"<li>{html.escape(f[0].upper() + f[1:])}</li>" for f in facts[:5])
        if not bullets:
            bullets = f"<li>{html.escape(product.vendor or voice.brand_name)} quality</li><li>Made for everyday use</li>"
        vendor = product.vendor or voice.brand_name
        desc = (
            f"<p>Meet the <strong>{html.escape(title)}</strong> from {html.escape(vendor)}, "
            f"made for {html.escape(voice.audience)} who want something that looks good and works hard every day. "
            f"It is simple to care for, easy to style, and designed to become a favourite you reach for again and again.</p>"
            f"<h3>Highlights</h3><ul>{bullets}</ul>"
            f"<p>Whether it is for you or a gift, the {html.escape(title)} is a reliable choice that fits right into "
            f"your routine. Order today and see why customers keep coming back to {html.escape(vendor)}.</p>"
        )
        seo_title = f"{title} | {vendor}"[:60]
        meta = f"Shop the {title} from {vendor}. {facts[0] + '. ' if facts else ''}Fast shipping and easy returns."
        if len(meta) > 160:
            meta = meta[:157].rsplit(" ", 1)[0] + "..."
        tags = _clean_tags([*product.tags, kind, vendor, *title.lower().split()[:3]])[:8]
        return GeneratedContent(title=title, description_html=desc, seo_title=seo_title,
                                seo_description=meta, tags=tags, image_alt=f"{title} by {vendor}"[:125])


async def generate_many(writer: Writer, products: list[Product], voice: BrandVoice,
                        concurrency: int = 5, retries: int = 3, base_delay: float = 1.0):
    """Generate content for many products. Returns [(product, content | None, error | None)] in input order.
    At most `concurrency` calls run at once; a failed call is retried with exponential backoff,
    and the semaphore is released while waiting so other products keep moving."""
    semaphore = asyncio.Semaphore(concurrency)

    async def one(product: Product):
        last_error = None
        for attempt in range(retries):
            try:
                async with semaphore:
                    return product, await writer.write(product, voice), None
            except Exception as e:  # noqa: BLE001 - report any failure for this product, keep the batch going
                last_error = f"{type(e).__name__}: {e}"
                if attempt < retries - 1:
                    await asyncio.sleep(base_delay * 2 ** attempt)
        return product, None, last_error

    return await asyncio.gather(*(one(p) for p in products))
