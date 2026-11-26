"""Email and SMS delivery. Chosen by EMAIL_BACKEND / SMS_BACKEND; tests swap in MemoryProvider.

Each provider's `send()` returns a provider reference or raises DeliveryError (temporary problems are
retried by the outbox; permanent ones are marked failed straight away).
"""
import logging
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

import httpx

from app.core.config import settings

log = logging.getLogger("notifications")


class DeliveryError(Exception):
    def __init__(self, message: str, permanent: bool = False):
        super().__init__(message)
        self.permanent = permanent


@dataclass
class Message:
    channel: str            # email | sms
    to: str
    body: str
    subject: str | None = None
    html: str | None = None
    sender_name: str | None = None
    reply_to: str | None = None
    template_id: str | None = None
    variables: dict = field(default_factory=dict)


class ConsoleProvider:
    """Development: writes the message to the server log instead of sending it."""
    name = "console"

    def send(self, m: Message) -> str:
        log.info("[%s → %s] %s\n%s", m.channel, m.to, m.subject or "", m.body)
        return "console"


class MemoryProvider:
    """Tests: keeps messages in a list. `fail_with` makes the next sends fail."""
    name = "memory"

    def __init__(self):
        self.sent: list[Message] = []
        self.fail_with: DeliveryError | None = None

    def send(self, m: Message) -> str:
        if self.fail_with:
            raise self.fail_with
        self.sent.append(m)
        return f"mem-{len(self.sent)}"


class SmtpProvider:
    name = "smtp"

    def send(self, m: Message) -> str:
        msg = EmailMessage()
        try:
            msg["From"] = formataddr((m.sender_name or "", settings.EMAIL_FROM))
            msg["To"] = m.to
            msg["Subject"] = m.subject or ""
            if m.reply_to:
                msg["Reply-To"] = m.reply_to
        except ValueError as e:                     # line breaks in a header: never send (header injection)
            raise DeliveryError(f"Invalid email header: {e}", permanent=True) from None
        msg["Message-ID"] = make_msgid()
        msg.set_content(m.body)
        if m.html:
            msg.add_alternative(m.html, subtype="html")
        try:
            if settings.SMTP_SSL:
                server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20, context=ssl.create_default_context())
            else:
                server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20)
            with server:
                if settings.SMTP_STARTTLS and not settings.SMTP_SSL:
                    server.starttls(context=ssl.create_default_context())
                if settings.SMTP_USERNAME:
                    server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
                server.send_message(msg)
        except smtplib.SMTPRecipientsRefused as e:
            raise DeliveryError(f"Address refused: {e}", permanent=True) from None
        except (smtplib.SMTPException, OSError) as e:
            raise DeliveryError(f"SMTP error: {e}") from None
        return msg["Message-ID"]


def _http(transport=None) -> httpx.Client:
    return httpx.Client(timeout=15, transport=transport)


class TwilioProvider:
    name = "twilio"

    def __init__(self, transport=None):
        self.transport = transport

    def send(self, m: Message) -> str:
        url = f"{settings.TWILIO_API_BASE}/Accounts/{settings.TWILIO_ACCOUNT_SID}/Messages.json"
        try:
            with _http(self.transport) as c:
                r = c.post(url, data={"To": _e164(m.to), "From": settings.TWILIO_FROM, "Body": m.body},
                           auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN))
        except httpx.HTTPError as e:
            raise DeliveryError(f"Twilio unreachable: {e}") from None
        if r.status_code >= 400:
            raise DeliveryError(f"Twilio {r.status_code}: {r.text[:200]}", permanent=400 <= r.status_code < 500 and r.status_code != 429)
        return r.json().get("sid", "")


class Msg91Provider:
    """MSG91 Flow API: India requires DLT-registered templates, so each SMS template needs its MSG91 template id."""
    name = "msg91"

    def __init__(self, transport=None):
        self.transport = transport

    def send(self, m: Message) -> str:
        if not m.template_id:
            raise DeliveryError("No MSG91 template id on this SMS template", permanent=True)
        body = {"template_id": m.template_id, "short_url": "0",
                "recipients": [{"mobiles": _e164(m.to).lstrip("+"), **{k: str(v) for k, v in m.variables.items()}}]}
        try:
            with _http(self.transport) as c:
                r = c.post(f"{settings.MSG91_API_BASE}/flow/", json=body, headers={"authkey": settings.MSG91_AUTH_KEY})
        except httpx.HTTPError as e:
            raise DeliveryError(f"MSG91 unreachable: {e}") from None
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code >= 400 or data.get("type") == "error":
            raise DeliveryError(f"MSG91 {r.status_code}: {str(data or r.text)[:200]}", permanent=400 <= r.status_code < 500 and r.status_code != 429)
        return str(data.get("message", ""))


def _e164(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if phone.strip().startswith("+"):
        return "+" + digits
    return "+91" + digits[-10:] if len(digits) >= 10 else "+" + digits


_providers: dict[str, object] = {}


def get_provider(channel: str):
    if channel not in _providers:
        kind = settings.EMAIL_BACKEND if channel == "email" else settings.SMS_BACKEND
        _providers[channel] = {"console": ConsoleProvider, "memory": MemoryProvider, "smtp": SmtpProvider,
                               "twilio": TwilioProvider, "msg91": Msg91Provider}[kind]()
    return _providers[channel]


def set_provider(channel: str, provider) -> None:
    """Tests: replace a channel's provider (None = back to the configured one)."""
    if provider is None:
        _providers.pop(channel, None)
    else:
        _providers[channel] = provider
