"""End-to-end alert delivery inside the laptop. No external mail or credentials."""
from email import policy
from email.parser import BytesParser
import secrets
import socket
import ssl
import sys

import pytest

import config
import db
import monitor
from tools.scraper import ScrapeResult


class LocalInbox:
    def __init__(self):
        self.received = []

    async def handle_DATA(self, server, session, envelope):
        if not session.ssl or not session.authenticated:
            return "530 TLS and authentication required"
        self.received.append(BytesParser(policy=policy.default).parsebytes(envelope.content))
        return "250 Accepted"


def test_drop_to_encrypted_local_inbox(tmp_path, monkeypatch):
    trustme = pytest.importorskip("trustme")
    controller = pytest.importorskip("aiosmtpd.controller")
    host = "127.0.0.1"
    with socket.socket() as sock:
        sock.bind((host, 0))
        port = sock.getsockname()[1]

    # This CA is trusted only by this test client. No system trust settings change.
    ca = trustme.CA()
    # Windows truststore is for outgoing clients. Use stdlib TLS for the test server.
    if sys.platform == "win32":
        import truststore
        truststore.extract_from_ssl()
    try:
        server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ca.issue_cert(host).configure_cert(server_tls)
    finally:
        if sys.platform == "win32":
            truststore.inject_into_ssl()
    client_tls = ssl.create_default_context()
    ca.configure_trust(client_tls)
    password = secrets.token_hex(16)
    inbox = LocalInbox()

    def authenticate(mechanism, login, secret):
        return login == b"demo" and secrets.compare_digest(secret, password.encode())

    server = controller.Controller(inbox, hostname=host, port=port, tls_context=server_tls,
                                   require_starttls=True, auth_required=True,
                                   auth_callback=authenticate, ready_timeout=10)
    for key, value in {
        "SMTP_ENABLED": True, "SMTP_HOST": host, "SMTP_PORT": port, "SMTP_USER": "demo",
        "SMTP_PASSWORD": password, "SMTP_FROM": "monitor@example.invalid",
        "SMTP_TO": "seller@example.invalid",
    }.items():
        monkeypatch.setattr(config, key, value)
    monkeypatch.setattr(ssl, "create_default_context", lambda: client_tls)
    sample = ScrapeResult("demo", "example.invalid", "Brush set", 269, "PKR", True,
                          "2026-12-12T10:00:00Z")
    monkeypatch.setattr(monitor, "collect", lambda urls: {"demo": sample})
    server.start()
    try:
        with db.database(tmp_path / "offline.db") as conn:
            db.init_db(conn)
            pid = db.add_product(conn, "own", "Brush set", 280, 200, 20)
            cid = db.add_competitor(conn, pid, "demo", "example.invalid", "Demo shop")
            db.save_price(conn, cid, 315, True, "2026-12-11T10:00:00Z")
            checks = monitor.run_monitor(conn)
            assert checks[0].recommendation.source == "template"
            monitor.run_monitor(conn)
            alert, = db.recent_alerts(conn)
            assert alert["status"] == "email_accepted"
        mail, = inbox.received
        assert mail["To"] == "seller@example.invalid"
        assert mail["Subject"] == "Competitor price drop"
        assert mail.get_content().strip() == alert["message"]
        assert "Rs. 268 (margin 25.37%)" in alert["message"]
    finally:
        server.stop()

