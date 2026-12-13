"""Test-recipient alerts. Save locally before attempting optional network delivery."""
from __future__ import annotations

import argparse
import logging
import re
import smtplib
import sqlite3
import ssl
import time
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

import requests

import config
import db

log = logging.getLogger("alerts")


@dataclass(frozen=True)
class Message:
    competitor_id: int
    price_pkr: int
    seller: str
    product: str
    previous: int
    own: int
    suggestion: str
    reason: str
    url: str

    def fields(self) -> dict[str, str]:
        percent = (self.previous - self.price_pkr) * 100 / self.previous
        values = {
            "seller": self.seller, "product": self.product,
            "previous": f"{self.previous:,}", "current": f"{self.price_pkr:,}",
            "drop": f"{percent:.2f}", "own": f"{self.own:,}",
            "suggestion": self.suggestion, "reason": self.reason, "link": self.url,
        }
        return {key: " ".join(value.split()) for key, value in values.items()}

    def text(self) -> str:
        if self.price_pkr >= self.previous:
            return ("Price update: {seller} · {product} moved from Rs. {previous} "
                    "to Rs. {current}. {reason} {link}").format(**self.fields())
        return ("Price drop alert: {seller} dropped {product} from Rs. {previous} "
                "to Rs. {current} (-{drop}%). Your price: Rs. {own}. "
                "Suggested: {suggestion}. {reason} {link}").format(**self.fields())


class Notifier(Protocol):
    def send(self, message: Message) -> bool: ...


class Dashboard:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.alert_id: int | None = None

    def send(self, message: Message) -> bool:
        self.alert_id = db.add_alert(self.conn, message.competitor_id, message.price_pkr,
                                     message.text())
        return self.alert_id is not None


def telegram_issues():
    patterns = {"TELEGRAM_BOT_TOKEN": r"[1-9][0-9]*:[A-Za-z0-9_-]{20,}",
                "TELEGRAM_CHAT_ID": r"-?[1-9][0-9]*"}
    issues = [key for key, pattern in patterns.items() if not re.fullmatch(pattern, getattr(config, key))]
    if not issues and config.TELEGRAM_CHAT_ID == config.TELEGRAM_BOT_TOKEN.partition(":")[0]:
        issues.append("TELEGRAM_CHAT_ID")
    return issues


def email_issues():
    missing = [key for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD") if not getattr(config, key)]
    return missing + [key for key in ("SMTP_FROM", "SMTP_TO")
                      if not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", getattr(config, key))]


def telegram_request(method, **params):
    # The URL contains the bot token. Never log URLs or raw request exceptions.
    endpoint = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{method}"
    for attempt in range(3):
        delay = 2 ** attempt
        try:
            response = requests.post(endpoint, json=params, timeout=(5, config.NOTIFY_TIMEOUT),
                                     allow_redirects=False)
            if response.status_code in (401, 404):
                return {}, "Telegram rejected the bot token."
            if response.status_code in (400, 403):
                return {}, "Check the chat ID and bot access. Send /start to the bot first."
            body = response.json()
            if response.status_code == 200 and body.get("ok") is True and isinstance(body.get("result"), dict):
                return body["result"], ""
            if response.status_code != 429:
                break
            delay = int(body.get("parameters", {}).get("retry_after", delay))
            if not 1 <= delay <= 5:
                break
        except requests.ConnectTimeout:
            # A connection timeout occurs before submission. Retry only once.
            if attempt:
                return {}, "Telegram connection timed out. Check access to api.telegram.org on this network."
        except (requests.RequestException, ValueError, AttributeError, TypeError, OverflowError):
            # An ambiguous response may mean a submission succeeded.
            break
        if attempt < 2:
            time.sleep(delay)
    return {}, "Telegram did not confirm the request. Check connectivity or try later."


def verify_sender():
    if config.TELEGRAM_CHAT_ID and config.TELEGRAM_CHAT_ID == config.TELEGRAM_BOT_TOKEN.partition(":")[0]:
        return "The recipient is the bot itself. Use the private chat ID after sending /start."
    if telegram_issues():
        return "Check TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env."
    bot, error = telegram_request("getMe")
    if error or not bot.get("is_bot"):
        return error or "Bot verification failed."
    chat, error = telegram_request("getChat", chat_id=config.TELEGRAM_CHAT_ID)
    if chat.get("is_bot"):
        return "The recipient must be a user or group."
    if error or str(chat.get("id")) != config.TELEGRAM_CHAT_ID:
        return error or "Telegram returned a different chat ID."
    return "Bot and chat verified. No message was sent."


class ConnectionTest:
    def text(self):
        return "Valtrix connection test. No price change was recorded."


class Telegram:
    def send(self, message: Message | ConnectionTest) -> bool:
        if not config.TELEGRAM_ENABLED or telegram_issues():
            return False
        result, error = telegram_request("sendMessage", chat_id=config.TELEGRAM_CHAT_ID,
                                         text=message.text()[:4096], link_preview_options={"is_disabled": True})
        if error:
            log.warning("%s", error)
        return bool(result.get("message_id")) and str(result.get("chat", {}).get("id")) == config.TELEGRAM_CHAT_ID


def smtp_session(mail=None):
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=config.NOTIFY_TIMEOUT) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
        if mail is not None:
            refused = smtp.send_message(mail, to_addrs=[config.SMTP_TO])
            return config.SMTP_TO not in refused


def verify_email():
    if email_issues():
        return "Check " + ", ".join(email_issues()) + " in .env."
    try:
        smtp_session()
        return "SMTP login verified. No email was sent."
    except smtplib.SMTPAuthenticationError:
        return "Login rejected. Check SMTP_USER and the app password."
    except (OSError, ValueError, RuntimeError):
        return "SMTP connection failed. Check the server and STARTTLS on port 587."


class Email:
    def send(self, message: Message | ConnectionTest) -> bool:
        if not config.SMTP_ENABLED or email_issues():
            return False
        mail = EmailMessage()
        mail["Subject"] = ("Valtrix connection test" if isinstance(message, ConnectionTest) else
                           "Competitor price drop" if message.price_pkr < message.previous else "Price increase")
        mail["From"] = config.SMTP_FROM
        mail["To"] = config.SMTP_TO
        mail.set_content(message.text())
        try:
            return smtp_session(mail)
        except (OSError, ValueError, RuntimeError) as error:
            log.warning("Email failed (%s).", type(error).__name__)
            return False


def deliver(message: Message) -> str:
    for name, channel in (("telegram", Telegram()), ("email", Email())):
        try:
            if channel.send(message):
                return name + "_accepted"
        except Exception as error:
            log.warning("%s unavailable (%s).", name, type(error).__name__)
    return "dashboard"


def main() -> int:
    config.setup_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Check connections without sending")
    mode.add_argument("--test", choices=("telegram", "email"),
                        help="Send a connection test to the configured recipient")
    args = parser.parse_args()
    if args.verify:
        bot, mail = verify_sender(), verify_email()
        print(bot)
        print(mail)
        return 0 if bot.startswith("Bot and chat verified") and mail.startswith("SMTP login verified") else 1
    if args.test:
        channel = Email() if args.test == "email" else Telegram()
        try:
            accepted = channel.send(ConnectionTest())
        except Exception as error:
            log.error("Test failed (%s).", type(error).__name__)
            return 1
        if accepted:
            log.info("%s accepted. Check the recipient device to confirm delivery.", args.test)
            return 0
        log.warning("%s not confirmed. Check local settings and provider status.", args.test)
        return 1

    with db.database() as conn:
        db.init_db(conn)
        rows = db.recent_alerts(conn)
        log.info("Recent dashboard alerts: %d", len(rows))
        for row in rows:
            log.info("%s | %s | %s", row["created_at"], row["status"], row["message"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())




