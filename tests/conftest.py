"""The test suite must never contact real alert recipients."""
import pytest
import config


@pytest.fixture(autouse=True)
def disable_external_alerts(monkeypatch):
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    monkeypatch.setattr(config, "TELEGRAM_ENABLED", False)
    monkeypatch.setattr(config, "SMTP_ENABLED", False)

