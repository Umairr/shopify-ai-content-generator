from app.models import BrandVoice, Severity
from app.quality import check, html_to_text

from conftest import good_content


def msgs(issues, severity=None):
    return [i.message for i in issues if severity is None or i.severity == severity]


def test_good_copy_has_no_issues(product):
    assert check(good_content(), product, BrandVoice()) == []


def test_seo_title_over_60_is_an_error(product):
    issues = check(good_content(seo_title="Classic Leather " + "x" * 60), product, BrandVoice())
    assert any("SEO title" in m and "max 60" in m for m in msgs(issues, Severity.error))


def test_meta_description_over_160_is_an_error(product):
    issues = check(good_content(seo_description="y" * 161), product, BrandVoice())
    assert any("Meta description" in m for m in msgs(issues, Severity.error))


def test_short_description_is_an_error(product):
    issues = check(good_content(description_html="<p>Nice jacket.</p>"), product, BrandVoice())
    assert any("only 2 words" in m for m in msgs(issues, Severity.error))


def test_placeholders_are_caught(product):
    html = good_content().description_html.replace("Soft", "[Brand] soft", 1)
    assert any("placeholder" in m for m in msgs(check(good_content(description_html=html), product, BrandVoice())))


def test_unsafe_html_is_an_error(product):
    html = good_content().description_html + "<script>alert(1)</script>"
    assert any("script" in m for m in msgs(check(good_content(description_html=html), product, BrandVoice()), Severity.error))


def test_banned_words_from_brand_voice(product):
    voice = BrandVoice(banned_words=["cheap"])
    html = good_content().description_html.replace("Soft", "Cheap and soft", 1)
    assert 'Uses banned word "cheap"' in msgs(check(good_content(description_html=html), product, voice))


def test_risky_claim_warns_only_when_not_in_product_data(product):
    html = good_content().description_html.replace("Soft", "100% waterproof, soft", 1)
    issues = check(good_content(description_html=html), product, BrandVoice(banned_words=[]))
    assert any('"100%"' in m for m in msgs(issues, Severity.warning))

    product.description_html += "<p>100% leather.</p>"
    issues = check(good_content(description_html=html), product, BrandVoice(banned_words=[]))
    assert not any('"100%"' in m for m in msgs(issues))


def test_keyword_missing_from_seo_title_warns(product):
    issues = check(good_content(seo_title="Northline outerwear for every single season"), product, BrandVoice())
    assert any("classic leather" in m for m in msgs(issues, Severity.warning))


def test_html_to_text():
    text, tags = html_to_text("<p>Hello <strong>there</strong></p><ul><li>One</li></ul>")
    assert text == "Hello thereOne" or text == "Hello there One"
    assert tags == {"p", "strong", "ul", "li"}
