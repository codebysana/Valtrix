"""Offline examples. Never send test data to a paid endpoint."""
import json
from decimal import Decimal
from unittest.mock import Mock

import httpx2
import pytest

import config
import db
import monitor
import pricing
from tools.scraper import ScrapeResult


@pytest.mark.parametrize("cost, margin, floor", [
    (200, 20, 250), (201, 20, 252), (100, 12.5, 115), (0, 20, 1), (100, 0, 100),
])
def test_margin_floor(cost, margin, floor):
    assert pricing.minimum_price(cost, margin) == floor


@pytest.mark.parametrize("cost, margin", [(-1, 20), (100, -1), (100, 100), (100, float("nan"))])
def test_bad_settings(cost, margin):
    with pytest.raises(ValueError):
        pricing.minimum_price(cost, margin)


@pytest.mark.parametrize("current, lowest, expected", [
    (280, 270, 269), (280, 230, 250), (280, 250, 250), (280, 313, 280),
    (240, 310, 250), (13000, 12500, 12499), (13000, 12499, 12499),
    (13000, 12508, 12500), (280, 251, 250),
])
def test_target(current, lowest, expected):
    d = pricing.suggest_price(current, 200, 20, [lowest + 100, lowest])
    assert d.suggested == expected
    assert d.margin_pct >= Decimal(20)
    assert d.suggested >= d.floor
    if lowest >= d.floor:
        assert d.suggested <= lowest


def test_no_valid_competitor():
    assert pricing.suggest_price(280, 200, 20, [0, -1]) is None


def test_real_sdk_with_local_transport(monkeypatch):
    """Exercise the installed SDK's request and response models entirely offline."""
    original = pricing.Anthropic
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "offline-test")

    def respond(request):
        body = json.loads(request.content)
        assert body["model"] == config.ANTHROPIC_MODEL
        assert "Rs. 269" in body["messages"][0]["content"]
        text = "Sab se kam price [LOW] hai. [PRICE] par margin [MARGIN] rahega."
        return httpx2.Response(200, json={
            "id": "msg_test", "type": "message", "role": "assistant", "model": body["model"],
            "content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 50, "output_tokens": 25},
        })

    def offline(**kwargs):
        assert kwargs["max_retries"] == 2
        return original(**kwargs, http_client=httpx2.Client(transport=httpx2.MockTransport(respond)))

    monkeypatch.setattr(pricing, "Anthropic", offline)
    d = pricing.suggest_price(280, 200, 20, [270])
    result = pricing.explain(d)
    assert result.source == "Claude"
    assert "Rs. 269" in result.explanation
    assert "25.65%" in result.explanation


def test_timeout_and_missing_key(monkeypatch):
    sdk = Mock(side_effect=TimeoutError())
    monkeypatch.setattr(pricing, "Anthropic", sdk)
    d = pricing.suggest_price(280, 200, 20, [230])
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    assert pricing.explain(d).source == "template"
    sdk.assert_not_called()
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "offline-test")
    assert pricing.explain(d).explanation == pricing.template(d)
    sdk.assert_called_once()


def test_claude_cannot_substitute_a_price(monkeypatch):
    from unittest.mock import MagicMock
    sdk = MagicMock()
    reply = sdk.return_value.__enter__.return_value.messages.create.return_value
    reply.stop_reason = "end_turn"
    reply.content = [Mock(type="text", text="Price Rs 99 rakhein. [LOW] [PRICE] [MARGIN].")]
    monkeypatch.setattr(pricing, "Anthropic", sdk)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "offline-test")
    d = pricing.suggest_price(280, 200, 20, [230])
    assert pricing.explain(d).source == "template"


@pytest.mark.parametrize("cost, stock, expected", [(200, True, 269), (None, True, None), (200, None, None)])
def test_monitor_integration(tmp_path, monkeypatch, cost, stock, expected):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    with db.database(tmp_path / "test.db") as conn:
        db.init_db(conn)
        pid = db.add_product(conn, "own", "Demo", 280, cost, 20)
        prices = {}
        for url, price, available in [("a", 275, stock), ("b", 270, stock), ("c", 220, False),
                                      ("d", 210, None), ("e", 50, True)]:
            cid = db.add_competitor(conn, pid, url, "example.org")
            db.save_price(conn, cid, 300, True, "2026-12-11T10:00:00Z")
            prices[url] = ScrapeResult(url, "example.org", "Demo", price, "PKR", available,
                                       "2026-12-12T10:00:00Z")
        monkeypatch.setattr(monitor, "collect", lambda urls: prices)
        calls = Mock(wraps=pricing.explain)
        monkeypatch.setattr(pricing, "explain", calls)
        checks = monitor.run_monitor(conn)
        assert checks[0].status == "DROP"
        if expected:
            assert checks[0].recommendation.decision.suggested == expected
            assert checks[1].recommendation == checks[0].recommendation
            calls.assert_called_once()
        else:
            assert checks[0].recommendation is None
            calls.assert_not_called()
        assert all(c.recommendation is None for c in monitor.run_monitor(conn))



@pytest.mark.parametrize("selling, margin, expected", [(280, 20, 224), (281, 20, 224), (313, 12.5, 273)])
def test_cost_ceiling_is_not_an_estimate(selling, margin, expected):
    assert pricing.maximum_cost(selling, margin) == expected
    assert pricing.minimum_price(expected, margin) <= selling
    assert pricing.minimum_price(expected + 1, margin) > selling


def test_claude_sdk_auth_failure_uses_template(monkeypatch):
    original = pricing.Anthropic
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "offline-test")
    calls = []

    def reject(request):
        calls.append(request.method)
        return httpx2.Response(401, json={"type": "error", "error": {
            "type": "authentication_error", "message": "Offline rejection"}})

    def offline(**kwargs):
        return original(**kwargs, http_client=httpx2.Client(transport=httpx2.MockTransport(reject)))

    monkeypatch.setattr(pricing, "Anthropic", offline)
    d = pricing.suggest_price(280, 200, 20, [269])
    outcome = pricing.explain(d)
    assert calls == ["POST"]
    assert outcome.source == "template"
    assert outcome.decision.suggested == 268
    assert "25.37%" in outcome.explanation
