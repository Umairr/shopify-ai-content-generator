import asyncio
import time
from types import SimpleNamespace as NS

from app.models import BrandVoice
from app.quality import check
from app.writer import DemoWriter, OpenAIWriter, generate_many

from conftest import good_content


def test_demo_writer_output_passes_quality_checks(product):
    content = asyncio.run(DemoWriter().write(product, BrandVoice()))
    errors = [i for i in check(content, product, BrandVoice()) if i.severity == "error"]
    assert errors == []
    assert "Northline" in content.seo_title and len(content.seo_title) <= 60
    assert "<li>Black leather</li>" in content.description_html


class FakeResponses:
    def __init__(self, parsed):
        self.parsed, self.calls = parsed, []

    async def parse(self, **kwargs):
        self.calls.append(kwargs)
        return NS(output_parsed=self.parsed)


def test_openai_writer_sends_schema_brand_rules_and_image(product):
    responses = FakeResponses(good_content())
    writer = OpenAIWriter("key", "gpt-test", client=NS(responses=responses))
    product.image_url = "https://cdn.shopify.com/jacket.jpg"
    result = asyncio.run(writer.write(product, BrandVoice(brand_name="Northline", banned_words=["cheap"])))

    call = responses.calls[0]
    assert result == good_content()
    assert call["model"] == "gpt-test" and call["text_format"].__name__ == "GeneratedContent"
    system = call["input"][0]["content"]
    assert "Northline" in system and "cheap" in system and "Never invent" in system
    user_parts = call["input"][1]["content"]
    assert {"type": "input_image", "image_url": "https://cdn.shopify.com/jacket.jpg"} in user_parts
    assert "Classic Leather Jacket" in user_parts[0]["text"]


def test_openai_writer_without_image_sends_text_only(product):
    responses = FakeResponses(good_content())
    asyncio.run(OpenAIWriter("k", "m", client=NS(responses=responses)).write(product, BrandVoice()))
    assert [p["type"] for p in responses.calls[0]["input"][1]["content"]] == ["input_text"]


class FlakyWriter:
    """Fails the first `fail_times` calls per product; tracks how many run at once."""
    mode = "test"

    def __init__(self, fail_times=0, always_fail=()):
        self.fail_times, self.always_fail = fail_times, set(always_fail)
        self.attempts, self.active, self.max_active = {}, 0, 0

    async def write(self, product, voice):
        self.attempts[product.id] = self.attempts.get(product.id, 0) + 1
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(0.01)
            if product.id in self.always_fail or self.attempts[product.id] <= self.fail_times:
                raise TimeoutError("model timeout")
            return good_content(title=f"Copy for {product.title}")
        finally:
            self.active -= 1


def _products(n, product):
    return [product.model_copy(update={"id": f"p{i}", "title": f"Item {i}"}) for i in range(n)]


def test_batch_respects_concurrency_and_keeps_order(product):
    writer = FlakyWriter()
    results = asyncio.run(generate_many(writer, _products(12, product), BrandVoice(), concurrency=3, base_delay=0))
    assert writer.max_active <= 3
    assert [p.id for p, _, _ in results] == [f"p{i}" for i in range(12)]
    assert all(c is not None and e is None for _, c, e in results)


def test_batch_retries_then_succeeds(product):
    writer = FlakyWriter(fail_times=2)
    results = asyncio.run(generate_many(writer, _products(2, product), BrandVoice(), retries=3, base_delay=0))
    assert all(c is not None for _, c, _ in results)
    assert writer.attempts == {"p0": 3, "p1": 3}


def test_batch_reports_failure_without_crashing(product):
    writer = FlakyWriter(always_fail={"p1"})
    results = asyncio.run(generate_many(writer, _products(3, product), BrandVoice(), retries=3, base_delay=0))
    _, content, error = results[1]
    assert content is None and "TimeoutError" in error
    assert results[0][1] is not None and results[2][1] is not None
    assert writer.attempts["p1"] == 3


def test_backoff_waits_longer_each_time(product):
    writer = FlakyWriter(fail_times=2)
    start = time.perf_counter()
    asyncio.run(generate_many(writer, _products(1, product), BrandVoice(), retries=3, base_delay=0.05))
    assert time.perf_counter() - start >= 0.05 + 0.10  # 0.05s then 0.10s
