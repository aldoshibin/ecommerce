"""Phase 11: the SMTP email provider against a stand-in SMTP server (no network): message format, TLS and login,
permanent vs temporary failures, and header injection through customer-controlled text."""
import smtplib

import pytest

from app.core.config import settings
from app.notifications import providers
from app.notifications.providers import DeliveryError, Message, SmtpProvider


class FakeSMTP:
    instances: list["FakeSMTP"] = []
    fail: Exception | None = None

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.calls, self.sent = host, port, [], []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.calls.append("quit")

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, u, p):
        self.calls.append(("login", u, p))

    def send_message(self, msg):
        if FakeSMTP.fail:
            raise FakeSMTP.fail
        self.sent.append(msg)


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.instances, FakeSMTP.fail = [], None
    monkeypatch.setattr(providers.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(providers.smtplib, "SMTP_SSL", FakeSMTP)
    for k, v in {"SMTP_HOST": "smtp.example.com", "SMTP_PORT": 587, "SMTP_USERNAME": "shop", "SMTP_PASSWORD": "pw",
                 "SMTP_STARTTLS": True, "SMTP_SSL": False, "EMAIL_FROM": "orders@shop.example"}.items():
        monkeypatch.setattr(settings, k, v)
    return FakeSMTP


def msg(**k):
    return Message(**{"channel": "email", "to": "asha@example.com", "subject": "Order ORD/1 confirmed", "body": "Hi Asha",
                      "html": "<p>Hi Asha</p>", "sender_name": "New Supermarket", "reply_to": "care@shop.example", **k})


def test_sends_multipart_email_over_starttls_with_login(smtp):
    ref = SmtpProvider().send(msg())
    s = smtp.instances[0]
    assert (s.host, s.port) == ("smtp.example.com", 587)
    assert s.calls[:2] == ["starttls", ("login", "shop", "pw")] and s.calls[-1] == "quit"
    m = s.sent[0]
    assert m["From"] == "New Supermarket <orders@shop.example>" and m["To"] == "asha@example.com" and m["Reply-To"] == "care@shop.example"
    assert m["Message-ID"] == ref and m.is_multipart()
    assert [p.get_content_type() for p in m.iter_parts()] == ["text/plain", "text/html"]


def test_implicit_tls_skips_starttls(smtp, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_SSL", True)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "")
    SmtpProvider().send(msg(html=None))
    assert smtp.instances[0].calls == ["quit"] and not smtp.instances[0].sent[0].is_multipart()


def test_refused_address_is_permanent_other_errors_retry(smtp):
    smtp.fail = smtplib.SMTPRecipientsRefused({"x@bad": (550, b"no such user")})
    with pytest.raises(DeliveryError) as e:
        SmtpProvider().send(msg())
    assert e.value.permanent is True
    smtp.fail = smtplib.SMTPServerDisconnected("connection lost")
    with pytest.raises(DeliveryError) as e:
        SmtpProvider().send(msg())
    assert e.value.permanent is False
    smtp.fail = OSError("network unreachable")
    with pytest.raises(DeliveryError) as e:
        SmtpProvider().send(msg())
    assert e.value.permanent is False


def test_header_injection_is_refused_not_sent(smtp):
    with pytest.raises(DeliveryError) as e:
        SmtpProvider().send(msg(subject="Hello\r\nBcc: everyone@example.com"))
    assert e.value.permanent is True
    assert smtp.instances == [] or smtp.instances[0].sent == []


def test_customer_names_cannot_inject_headers(client):
    r = client.post("/api/v1/auth/register", json={"full_name": "Asha\r\nBcc: spam@example.com", "email": "asha@example.com",
                                                   "password": "Passw0rd!"})
    assert r.status_code == 422 or "\n" not in r.json()["user"]["full_name"]
