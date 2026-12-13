"""Tests for the price parser. Run from the project folder: python -m pytest -v"""
import pytest

from tools.price_parser import parse_price


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Rs. 12,499", 12499),            # the classic Daraz look
        ("PKR 12499", 12499),             # no comma
        ("12,499/-", 12499),              # old-style shop price tag
        ("Rs.3,890", 3890),               # no space after the dot (Zellbury)
        ("Rs 2.19 Lac", 219000),          # OLX writes big prices in lacs
        ("Rs 2 Lac", 200000),             # whole lac
        ("Rs 1.5 Crore", 15000000),       # crore, for completeness
        ("  RS 1,299.00  ", 1299),        # upper case, padding, .00 paisa
        ("₨ 45,000", 45000),              # rupee sign
        ("PKR12,499", 12499),             # glued to the number
        ("Rs. 1,25,000", 125000),         # Pakistani lakh-style commas
        ("Rs.\u00a0800", 800),            # non-breaking space from HTML
        ("Rs. 12,499.50", 12500),         # rounds half up to whole rupees
        ("Rs. 800 Rs. 1,200", 800),       # sale price first, crossed-out second
        ("3,890", 3890),                  # bare number, like a meta tag value
    ],
)
def test_parses_messy_prices(text, expected):
    assert parse_price(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "   ",
        "Rs. 0",                          # zero is never a real price
        "Call for price",
        "Out of stock",
        "Rs.",                            # currency with no number
        "Contact 0300 1234567",           # phone number, not a price
        "Free delivery over 5 items",     # digits inside a sentence
    ],
)
def test_returns_none_when_unsure(text):
    assert parse_price(text) is None


@pytest.mark.parametrize("text", [
    "Rs. 12,49", "Rs. 2,,500", "PKR 1.2.3", "Rs 500-900", "Rs 4k", "Rs 12 499",
])
def test_rejects_partial_prices(text):
    assert parse_price(text) is None
