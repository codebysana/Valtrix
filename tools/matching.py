"""Explainable filters for Pakistani marketplace listings."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from tools.pages import site_of


@dataclass(frozen=True)
class Product:
    url: str
    title: str
    price_pkr: int
    brand: str = ""
    model: str = ""
    condition: str = "new"

    def query(self) -> str:
        parts = [self.title]
        for field in (self.brand, self.model):
            if field and not words(field) <= words(self.title):
                parts.append(field)
        return " ".join(parts) + " Pakistan"


def listing_id(url: str) -> str:
    """Tracking tags and alternative slugs must not create competitors."""
    site = site_of(url)
    path = urlparse(url).path.lower().rstrip("/")
    pattern = {"daraz.pk": r"-i(\d+)", "olx.com.pk": r"-iid-(\d+)"}.get(site)
    if pattern and (match := re.search(pattern, path)):
        return f"{site}/{match[1]}"
    return site + path


def words(text: str) -> set[str]:
    text = re.sub(r"(\d)[- ]*(gb|tb|pcs?|pieces?)\b", r"\1 \2", text.casefold())
    aliases = {"pcs": "piece", "pieces": "piece", "pc": "piece", "brushes": "brush"}
    return {aliases.get(word, word) for word in re.findall(r"[a-z0-9]+", text)}


def mismatch(product: Product, title: str) -> str | None:
    """A missing attribute is safer to reject than a confidently wrong variant."""
    actual = words(title)
    wanted = words(product.title + " " + product.model + " " + product.brand)
    if not actual:
        return "missing listing title"
    extras = actual - wanted
    accessories = extras & {"case", "cover", "protector", "charger", "cable", "strap",
                            "adapter", "replacement", "holder", "pouch", "tempered"}
    if accessories:
        return "accessory: " + ", ".join(sorted(accessories))
    used = actual & {"used", "preowned", "refurbished", "secondhand"}
    if product.condition == "new" and (used or re.search(r"\b(pre[- ]owned|second[- ]hand)\b", title, re.I)):
        return "used or refurbished item"
    if product.condition == "used" and ("sealed" in actual or "brand new" in title.lower()):
        return "new item instead of used"
    if words(product.brand) - actual:
        return "brand not confirmed"
    if words(product.model) - actual:
        return "different or missing model"
    for token in words(product.title):
        if any(char.isdigit() for char in token) and token not in actual:
            return f"missing model or size: {token}"
    variants = {"pro", "max", "plus", "mini", "ultra", "lite", "fe"}
    if (wanted & variants) != (actual & variants):
        return "different model variant"
    if "pta" in wanted:
        seller_non_pta = bool(re.search(r"\bnon[- ]?pta\b", product.title, re.I))
        if "pta" not in actual or seller_non_pta != bool(re.search(r"\bnon[- ]?pta\b", title, re.I)):
            return "different or unknown PTA status"
    for unit in ("gb", "tb", "piece"):
        if unit in wanted:
            expected = re.findall(r"(\d+)[- ]*(?:pcs?|pieces?)\b" if unit == "piece"
                                  else rf"(\d+)\s*{unit}\b", product.title + " " + product.model, re.I)
            for number in expected:
                suffix = r"(?:pcs?|pieces?)" if unit == "piece" else unit
                if not re.search(rf"\b{number}[- ]*{suffix}\b", title, re.I):
                    return f"missing {number} {unit}"
    keywords = words(product.title) - {"the", "a", "and", "with", "for", "in", "of", "new"}
    if not keywords or len(keywords & actual) < len(keywords) * 0.6:
        return "too few title keywords"
    return None


