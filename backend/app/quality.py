"""Deterministic checks on generated copy. No model involved: the same draft always gets
the same issues, so merchants (and tests) can trust them.

Errors block approval until the merchant fixes them; warnings are shown but don't block."""

import re
from html.parser import HTMLParser

from .models import BrandVoice, GeneratedContent, Issue, Product, Severity

ALLOWED_TAGS = {"p", "ul", "ol", "li", "strong", "em", "b", "i", "h3", "h4", "br"}
PLACEHOLDER = re.compile(r"\[[^\]]{1,40}\]|\{\{.*?\}\}|lorem ipsum", re.IGNORECASE)
RISKY_CLAIMS = ["100%", "guaranteed", "guarantee", "#1", "number one", "fda approved", "cures", "miracle",
                "risk-free", "best in the world", "clinically proven"]


class _TagCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags: set[str] = set()
        self.text: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)

    def handle_data(self, data):
        self.text.append(data)


def html_to_text(html: str) -> tuple[str, set[str]]:
    p = _TagCollector()
    p.feed(html or "")
    return " ".join("".join(p.text).split()), p.tags


def _len_check(issues, field, value, lo, hi, label):
    n = len(value.strip())
    if n == 0:
        issues.append(Issue(field=field, severity=Severity.error, message=f"{label} is empty"))
    elif n > hi:
        issues.append(Issue(field=field, severity=Severity.error, message=f"{label} is {n} characters (max {hi})"))
    elif n < lo:
        issues.append(Issue(field=field, severity=Severity.warning, message=f"{label} is {n} characters (aim for {lo}-{hi})"))


def check(content: GeneratedContent, product: Product, voice: BrandVoice) -> list[Issue]:
    issues: list[Issue] = []
    text, tags = html_to_text(content.description_html)
    source_text = f"{product.title} {html_to_text(product.description_html)[0]} {' '.join(product.tags)}".lower()

    _len_check(issues, "title", content.title, 10, 70, "Title")
    _len_check(issues, "seo_title", content.seo_title, 30, 60, "SEO title")
    _len_check(issues, "seo_description", content.seo_description, 70, 160, "Meta description")
    _len_check(issues, "image_alt", content.image_alt, 10, 125, "Image alt text")

    words = len(text.split())
    if words < 50:
        issues.append(Issue(field="description_html", severity=Severity.error, message=f"Description is only {words} words (min 50)"))
    elif words > 300:
        issues.append(Issue(field="description_html", severity=Severity.warning, message=f"Description is {words} words (aim for 80-250)"))

    bad_tags = sorted(tags - ALLOWED_TAGS)
    if bad_tags:
        issues.append(Issue(field="description_html", severity=Severity.error,
                            message=f"Unsupported HTML tags: {', '.join(bad_tags)}"))

    if not 3 <= len(content.tags) <= 10:
        issues.append(Issue(field="tags", severity=Severity.warning, message=f"{len(content.tags)} tags (aim for 3-10)"))

    all_copy = " ".join([content.title, text, content.seo_title, content.seo_description])
    if PLACEHOLDER.search(all_copy):
        issues.append(Issue(field="description_html", severity=Severity.error, message="Contains a placeholder like [Brand] or lorem ipsum"))

    lower = all_copy.lower()
    for word in voice.banned_words:
        if word and word.lower() in lower:
            issues.append(Issue(field="description_html", severity=Severity.error, message=f'Uses banned word "{word}"'))

    for claim in RISKY_CLAIMS:
        if claim in lower and claim not in source_text:
            issues.append(Issue(field="description_html", severity=Severity.warning,
                                message=f'Claim "{claim}" is not in the product data: check it is true'))

    keyword = " ".join(product.title.split()[:2]).lower()
    if keyword and keyword not in content.seo_title.lower():
        issues.append(Issue(field="seo_title", severity=Severity.warning,
                            message=f'SEO title doesn\'t include "{keyword}"'))
    return issues
