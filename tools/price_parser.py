"""Turn messy Pakistani price text into a whole number of rupees.

The rule: if we can't be sure, return None. A missing price is better than a
wrong one, because a wrong one could trigger a fake price-drop alert.
"""
from __future__ import annotations

import logging
import re
from decimal import Decimal, ROUND_HALF_UP

log = logging.getLogger(__name__)

# One amount: digits with optional commas ("12,499" or Pakistani "1,25,000")
# and an optional decimal part.
_AMOUNT = r"(?P<num>(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3}|\d+)(?:\.\d{1,2})?)"

# OLX writes big prices as "2.19 Lac". 1 lac (lakh) = 100,000, 1 crore = 10,000,000.
_UNIT = r"(?:\s*(?P<unit>crore|lakhs?|lacs?))?"

# "Rs", "Rs.", "PKR" or the rupee sign. The lookbehind stops "hours 5" from
# matching as "rs 5".
_CURRENCY = r"(?:(?<![a-z])(?:rs\.?|pkr)|₨)"

# Case 1: a currency marker right before the number ("Rs. 12,499", "PKR12499").
_WITH_CURRENCY = re.compile(_CURRENCY + r"\s*" + _AMOUNT + _UNIT + r"(?!\w|[.,]\d|,,|\s*\d|\s*[-–]\s*\d)", re.IGNORECASE)

# Case 2: the whole string is just the number ("12,499/-", "3,890"). We only
# accept this when nothing else is in the string, so phone numbers and random
# digits inside a sentence don't get mistaken for prices.
_BARE = re.compile(r"^\s*" + _AMOUNT + _UNIT + r"\s*(?:/-|/=)?\s*$", re.IGNORECASE)


def parse_price(text: str | None) -> int | None:
    """Return the price in whole rupees, or None (with a logged reason).

    If the text holds several prices ("Rs. 800 Rs. 1,200"), the first one wins.
    Shops list the selling price first and the crossed-out price after it.
    """
    if text is None or not text.strip():
        log.warning("Price text is empty")
        return None

    match = _WITH_CURRENCY.search(text) or _BARE.match(text)
    if match is None:
        log.warning("No price found in text: %r", text)
        return None

    amount = Decimal(match.group("num").replace(",", ""))
    unit = (match.group("unit") or "").lower()
    if unit.startswith("cr"):
        amount *= 10_000_000
    elif unit:
        amount *= 100_000

    # Round half up, the way a person would ("12,499.50" -> 12,500).
    rupees = int(amount.to_integral_value(rounding=ROUND_HALF_UP))
    if rupees <= 0:
        log.warning("Price is zero in text: %r", text)
        return None
    return rupees

