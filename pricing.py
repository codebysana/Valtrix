"""Set PKR prices locally. Claude can explain a decision but cannot edit it."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN
from typing import Iterable

import config
from anthropic import Anthropic

log = logging.getLogger("pricing")


@dataclass(frozen=True)
class Decision:
    current: int
    lowest: int
    floor: int
    suggested: int
    margin_pct: Decimal
    reason: str


@dataclass(frozen=True)
class Recommendation:
    decision: Decision
    explanation: str
    source: str


def minimum_price(cost: int, minimum_margin_pct: float) -> int:
    """Gross margin is (price - cost) / price. Round up to protect the floor."""
    margin = Decimal(str(minimum_margin_pct))
    if type(cost) is not int or cost < 0:
        raise ValueError("Cost must be a nonnegative whole PKR amount.")
    if not margin.is_finite() or not 0 <= margin < 100:
        raise ValueError("Minimum margin must be at least 0% and below 100%.")
    exact = Decimal(cost) * 100 / (100 - margin)
    return max(1, int(exact.to_integral_value(rounding=ROUND_CEILING)))


def maximum_cost(selling: int, minimum_margin_pct: float) -> int:
    """Highest whole-rupee cost compatible with a target, never a purchase estimate."""
    if type(selling) is not int or selling <= 0:
        raise ValueError("Selling price must be a positive whole PKR amount.")
    margin = Decimal(str(minimum_margin_pct))
    if not margin.is_finite() or not 0 <= margin < 100:
        raise ValueError("Minimum margin must be at least 0% and below 100%.")
    return int(Decimal(selling) * (100 - margin) / 100)


def competitive_price(lowest: int, floor: int) -> int:
    """Prefer 49/50 or 99/00 endings, but do not give up more than 1% for one."""
    if lowest <= floor:
        return floor
    if lowest % 50 == 49:
        return lowest
    target = lowest - 1
    if target % 50 == 49:
        return target
    rounded = target - target % 50
    if rounded >= floor and (lowest - rounded) * 100 <= lowest:
        return rounded
    return target


def suggest_price(current: int, cost: int, minimum_margin_pct: float,
                  in_stock_prices: Iterable[int]) -> Decision | None:
    if type(current) is not int or current <= 0:
        raise ValueError("Current price must be a positive whole PKR amount.")
    floor = minimum_price(cost, minimum_margin_pct)
    lowest = min((p for p in in_stock_prices if type(p) is int and p > 0), default=None)
    if lowest is None:
        return None

    if lowest < floor:
        suggested, reason = floor, "protect"
    elif floor <= current <= lowest:
        suggested, reason = current, "keep"
    elif current < floor:
        suggested, reason = floor, "restore"
    else:
        suggested, reason = competitive_price(lowest, floor), "compete"

    margin = Decimal(suggested - cost) * 100 / suggested
    return Decision(current, lowest, floor, suggested,
                    margin.quantize(Decimal("0.01"), rounding=ROUND_DOWN), reason)


def template(d: Decision) -> str:
    reasons = {
        "protect": "Is price ko match karne se minimum margin poora nahi hoga.",
        "keep": "Aapki price pehle hi competitive hai, is liye ise barqarar rakhein.",
        "restore": "Minimum margin ke liye apni price barhana zaroori hai.",
        "compete": "Aap apna minimum margin bachate hue price kam kar sakte hain.",
    }
    return (f"Sab se kam in-stock price Rs. {d.lowest:,} hai. {reasons[d.reason]} "
            f"Rs. {d.suggested:,} par aapka margin {d.margin_pct}% rahega.")


def explain(d: Decision) -> Recommendation:
    fallback = Recommendation(d, template(d), "template")
    if not config.ANTHROPIC_API_KEY:
        return fallback

    # Send only the confirmed price facts, never credentials, URLs or raw listing text.
    values = {"[LOW]": f"Rs. {d.lowest:,}", "[PRICE]": f"Rs. {d.suggested:,}",
              "[MARGIN]": f"{d.margin_pct}%"}
    prompt = (
        "Explain this fixed decision in 2 or 3 short Roman Urdu sentences for a Pakistani seller. "
        "Return only the explanation. Retain each placeholder [LOW], [PRICE], [MARGIN] once. "
        "Do not write any digits, additional amounts or advice. "
        f"Facts: lowest in-stock [LOW]={values['[LOW]']}, recommended [PRICE]={values['[PRICE]']}, "
        f"gross margin at that price [MARGIN]={values['[MARGIN]']}. "
        f"Meaning to preserve: {fallback.explanation}"
    )
    try:
        with Anthropic(api_key=config.ANTHROPIC_API_KEY, timeout=config.ANTHROPIC_TIMEOUT,
                       max_retries=2) as client:
            message = client.messages.create(
                model=config.ANTHROPIC_MODEL, max_tokens=220,
                messages=[{"role": "user", "content": prompt}],
            )
        text = " ".join(block.text.strip() for block in message.content if block.type == "text")
        sentences = re.split(r"(?<=[.!?])\s+", text.strip())
        if (message.stop_reason != "end_turn" or len(sentences) not in (2, 3)
                or re.search(r"\d", text) or len(text) > 450
                or any(text.count(tag) != 1 for tag in values)):
            log.warning("Claude explanation did not preserve the required format. Using template.")
            return fallback
        for tag, value in values.items():
            text = text.replace(tag, value)
        return Recommendation(d, text, "Claude")
    except Exception as error:
        log.warning("Claude unavailable (%s). Using template.", type(error).__name__)
        return fallback


if __name__ == "__main__":
    config.setup_logging()
    # Synthetic values only. No SQLite writes or paid calls in this demo.
    for prices in ([270], [235], [313, 315]):
        decision = suggest_price(280, 200, 20, prices)
        if decision:
            log.info("DEMO | cost Rs 200 | floor Rs %d | %s", decision.floor, template(decision))


