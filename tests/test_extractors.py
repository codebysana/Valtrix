"""Tests for the per-site extractors, using tiny HTML snippets shaped like the
real pages we saw in the Phase 0 spike (not the full pages)."""
from tools.scraper import extract_product, site_of

DARAZ = """
<title>Brush Set | Daraz.pk</title>
<script type="application/ld+json">
{"@type":"Product","name":"13 Pcs Brush Set","offers":{"@type":"Offer","availability":"https://schema.org/InStock"}}
</script>
<div class="pdp-product-price"></div>
<script>var d = {"pdt_price":"Rs. 800","extraInfo":{}}</script>
"""

OLX = """
<h1>Apple iPhone 15 Pro 256Gb</h1>
<span aria-label="Price">Rs 2.19 Lac</span>
<div aria-label="Price"><span>Rs 2.80 Lac</span></div>
"""

ZELLBURY = """
<meta property="og:title" content="Co-Ord Set - 2839">
<meta property="og:price:amount" content="3,890">
<meta property="og:price:currency" content="PKR">
<p>Installment Rs.1,491</p><p>Delivery Rs. 200</p>
"""


def test_site_of_strips_www():
    assert site_of("https://www.daraz.pk/products/x.html?a=1") == "daraz.pk"
    assert site_of("https://zellbury.com/products/x") == "zellbury.com"


def test_daraz_price_from_embedded_json_and_stock_from_json_ld():
    found = extract_product("daraz.pk", DARAZ)
    assert found.price_text == "Rs. 800"
    assert found.title == "13 Pcs Brush Set"
    assert found.in_stock is True


def test_olx_takes_first_price_not_related_ads():
    found = extract_product("olx.com.pk", OLX)
    assert found.price_text == "Rs 2.19 Lac"
    assert found.title == "Apple iPhone 15 Pro 256Gb"
    assert found.in_stock is None  # OLX does not say


def test_zellbury_uses_meta_price_not_installment_or_delivery():
    found = extract_product("zellbury.com", ZELLBURY)
    assert found.price_text == "3,890"
    assert found.currency == "PKR"
    assert found.title == "Co-Ord Set - 2839"


def test_page_without_price_gives_no_price_text():
    assert extract_product("daraz.pk", "<html>nothing here</html>").price_text is None


def test_daraz_sale_beats_original_and_analytics():
    page = DARAZ + """
    <span class="pdp-price_type_deleted">Rs. 800</span>
    <span class="pdp-price pdp-price_type_normal">Rs. 280</span>
    """
    assert extract_product("daraz.pk", page).price_text == "Rs. 280"


def test_daraz_deleted_price_alone_cannot_confirm_sale_price():
    page = DARAZ + '<span class="pdp-price_type_deleted">Rs. 800</span>'
    assert extract_product("daraz.pk", page).price_text is None


def test_daraz_stock_signals():
    button = '<button class="add-to-cart-buy-now-btn"><span>Add to Cart</span></button>'
    assert extract_product("daraz.pk", button).in_stock is True
    assert extract_product("daraz.pk", button.replace("button class", "button disabled class")).in_stock is None
    assert extract_product("daraz.pk", DARAZ.replace("InStock", "OutOfStock") + button).in_stock is False


def test_olx_missing_main_price_does_not_use_related_ad():
    page = '<div aria-label="Related Ads"><span aria-label="Price">Rs 500</span></div>'
    assert extract_product("olx.com.pk", page).price_text is None


def test_olx_exact_listing_metadata_beats_rounded_display():
    page = '<meta property="product:price:amount" content="219500">' + OLX
    assert extract_product("olx.com.pk", page).price_text == "219500"


def test_stock_requires_specific_evidence():
    assert extract_product("zellbury.com", ZELLBURY).in_stock is None
    page = ZELLBURY + '<meta property="product:availability" content="out of stock">'
    assert extract_product("zellbury.com", page).in_stock is False


def test_bad_schema_and_ambiguous_sizes_are_skipped():
    page = """
    <script type="application/ld+json">null</script>
    <script type="application/ld+json">{"@graph":null}</script>
    <script type="application/ld+json">
    {"@type":"Product","offers":[{"price":"500"},{"price":"600"}]}
    </script>
    """
    assert extract_product("zellbury.com", page).price_text is None


def test_clean_result_keeps_original_time(monkeypatch):
    from tools import scraper

    url = "https://www.daraz.pk/products/example"
    stamp = "2026-12-12T15:36:43+00:00"
    page = {"html": DARAZ, "scraped_at": stamp}
    monkeypatch.setattr(scraper, "fetch", lambda url, force: page)
    result = scraper.scrape_product(url)
    assert result == scraper.ScrapeResult(url, "daraz.pk", "13 Pcs Brush Set", 800, "PKR", True, stamp)
    page["html"] = ZELLBURY.replace("PKR", "USD")
    assert scraper.scrape_product("https://zellbury.com/products/example") is None
    page["html"] = DARAZ.replace("Rs. 800", "Call seller")
    assert scraper.scrape_product(url) is None

def test_samsung_selected_price_excludes_other_storage_and_instalments():
    from tools.scraper import extract_product
    html = ("Buy Galaxy S26 Ultra 512GB for <b>Rs. 446,999</b> or Rs. 43,210/month "
            "Buy Galaxy S26 Ultra 256GB for <b>Rs. 390,999</b> or Rs. 37,797/month")
    assert extract_product("samsung.com", html).price_text == "390,999"
    assert extract_product("samsung.com", html.replace("256GB", "1TB")).price_text is None
