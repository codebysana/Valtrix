"""Offline tests. No API keys or credits needed."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import config
import credits
import spike_test
from tools import pages

URL = "https://www.daraz.pk/products/example"


@pytest.fixture
def sdk(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(config, "CREDIT_LOG_FILE", tmp_path / "calls.csv")
    monkeypatch.setattr(credits, "_this_run", [])
    monkeypatch.setenv("OLOSTEP_API_KEY", "offline-test")
    client = Mock()
    monkeypatch.setattr(pages, "Olostep", client)
    create = client.return_value.scrapes.create
    create.return_value = SimpleNamespace(html_content="page", markdown_content="Rs 100", json_content="{}")
    return create


def test_one_call_for_three_formats(sdk):
    page = pages.fetch(URL, llm=True)
    assert pages.fetch(URL) == page
    sdk.assert_called_once()
    assert sdk.call_args.kwargs["formats"] == ["markdown", "html", "json"]
    assert sdk.call_args.kwargs["wait_before_scraping"] == 5000
    assert credits.lifetime_total() == 10


def test_failed_site_cools_down_and_next_site_runs(sdk):
    sdk.side_effect = [TimeoutError(), sdk.return_value]
    assert pages.fetch(URL) is None
    assert pages.fetch(URL) is None
    assert pages.fetch("https://zellbury.com/products/example")
    assert sdk.call_count == 2
    assert "1 failed" in credits.run_summary()


def test_force_and_budget(sdk, monkeypatch):
    monkeypatch.setattr(config, "CREDIT_BUDGET", 2)
    assert pages.fetch(URL)
    assert pages.fetch(URL, force=True)
    assert pages.fetch(URL, force=True) is None
    assert sdk.call_count == 2
    assert spike_test.logged_urls() == [URL]


def test_olx_price_hint():
    assert spike_test.PRICE_HINT.findall("Motors.123 Rs 2.19 Lac") == ["Rs 2.19 Lac"]
