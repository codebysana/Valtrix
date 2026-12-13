"""Offline Phase 2 tests with synthetic listings and temporary reviews."""
from unittest.mock import Mock

import pytest

import config
from tools import finder
from tools.matching import Product, listing_id, mismatch
from tools.scraper import ScrapeResult

SELLER = Product("https://www.daraz.pk/products/set-i123-s4.html", "13 pcs makeup brush set", 280)
PHONE = Product("https://www.olx.com.pk/item/example-iid-123", "Apple iPhone 15 Pro 256GB",
                219000, "Apple", "iPhone 15 Pro")


@pytest.mark.parametrize("title", [
    "Apple iPhone 15 Pro 256GB case", "Apple iPhone 15 Pro Max 256GB",
    "Apple iPhone 14 Pro 256GB", "Apple iPhone 15 Pro 128GB",
    "Used Apple iPhone 15 Pro 256GB", "Refurbished Apple iPhone 15 Pro 256GB",
])
def test_wrong_phone(title):
    assert mismatch(PHONE, title)


def test_product_identity():
    assert listing_id(SELLER.url) == listing_id("https://daraz.pk/products/other-i123-s5.html?abc=1")
    assert mismatch(SELLER, "13-piece Makeup Brushes Set Kit") is None
    assert mismatch(SELLER, "12 pcs makeup brush set")
    assert mismatch(PHONE, "Apple iPhone 15 Pro 256 GB") is None


def link(i):
    return {"title": SELLER.title, "url": f"https://daraz.pk/products/set-i{i}.html"}


def listing(i, price=270, stock=True):
    return ScrapeResult(link(i)["url"], "daraz.pk", SELLER.title, price, "PKR", stock, "test")


def test_decisions_and_limit(monkeypatch):
    scrape = Mock(side_effect=[TimeoutError(), listing(2, 900), listing(3, stock=False),
                               listing(4), None])
    monkeypatch.setattr(finder, "scrape_product", scrape)
    rows = finder.evaluate(SELLER, [link(123), link(1), link(1), link(2), link(3), link(4), link(5), link(6)])
    assert scrape.call_count == 5
    assert [r["url"] for r in rows if r["keep"]] == [link(4)["url"]]
    assert all(row["reason"] for row in rows)
    assert "limit" in rows[-1]["reason"]


def test_approval_is_explicit_and_reusable(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REVIEW_DIR", tmp_path)
    search = Mock(return_value=[link(123), link(1), link(2)])
    monkeypatch.setattr(finder, "search", search)
    monkeypatch.setattr(finder, "scrape_product", Mock(side_effect=[listing(1), listing(2)]))
    review = finder.discover(SELLER)
    assert finder.load_approved(SELLER.url) is None
    assert finder.discover(SELLER) == review
    with pytest.raises(ValueError):
        finder.approve(SELLER.url, [1])
    assert finder.approve(SELLER.url, [3]) == [review[2]]
    assert finder.discover(SELLER) == [review[2]]
    assert search.call_count == 1


def test_untrusted_links():
    assert not finder.product_link("https://www.daraz.pk.example.org/products/phone")
    assert not finder.product_link("https://www.olx.com.pk/items/q-iphone")
    assert finder.product_link("https://zellbury.com/products/co-ord-set")


def test_hidden_brand_is_checked(monkeypatch):
    product = Product(SELLER.url, SELLER.title, 280, brand="No Brand")
    monkeypatch.setattr(finder, "scrape_product", Mock(return_value=listing(1)))
    markdown = "Brand: [Wanter](example)\nSold by\n\n[Example Shop](example)"
    monkeypatch.setattr(finder.cache, "get", lambda key: {"md": markdown})
    row = finder.evaluate(product, [link(1)])[0]
    assert not row["keep"]
    assert row["brand"] == "Wanter"
    assert row["seller"] == "Example Shop"
    assert "different brand" in row["reason"]
