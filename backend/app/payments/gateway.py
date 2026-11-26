"""Payment gateways.

`RazorpayGateway` talks to Razorpay's REST API (orders, payments, refunds) with HTTP basic auth.
`FakeGateway` is a local stand-in for development and automated tests: it behaves like Razorpay
(order ids, payment ids, the same checkout signature scheme) but needs no network or account.
Choose with PAYMENT_GATEWAY=razorpay|fake.

Security rules that hold for both:
- The checkout signature is HMAC-SHA256(order_id + "|" + payment_id, key_secret); it is always verified.
- Even with a valid signature, the payment is fetched from the gateway and its status, amount and order
  are checked before anything is marked paid. The browser's word is never enough.
- Webhooks are verified with HMAC-SHA256(raw body, webhook secret) before being read.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import httpx

from app.core.config import settings
from app.core.exceptions import AppError


def to_paise(amount: Decimal) -> int:
    return int((Decimal(amount) * 100).quantize(Decimal("1"), ROUND_HALF_UP))


def hmac_hex(secret: str, message: bytes | str) -> str:
    if isinstance(message, str):
        message = message.encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def checkout_signature_valid(secret: str, order_id: str, payment_id: str, signature: str) -> bool:
    if not (secret and order_id and payment_id and signature):
        return False
    return hmac.compare_digest(hmac_hex(secret, f"{order_id}|{payment_id}"), signature)


def webhook_signature_valid(secret: str, body: bytes, signature: str | None) -> bool:
    if not (secret and signature):
        return False
    return hmac.compare_digest(hmac_hex(secret, body), signature)


@dataclass
class GatewayPayment:
    id: str
    order_id: str
    amount_paise: int
    status: str            # created | authorized | captured | failed | refunded
    method: str | None
    raw: dict


@dataclass
class GatewayRefund:
    id: str
    status: str            # processed | pending | failed
    raw: dict


class GatewayError(AppError):
    def __init__(self, message: str = "The payment service didn't respond. Please try again in a moment."):
        super().__init__(message, "payment_gateway_error", 502)


class RazorpayGateway:
    name = "razorpay"

    def __init__(self, key_id: str, key_secret: str, webhook_secret: str, base_url: str, transport: httpx.BaseTransport | None = None):
        if not key_id or not key_secret:
            raise RuntimeError("RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET must be set when PAYMENT_GATEWAY=razorpay")
        self.key_id, self.key_secret, self.webhook_secret = key_id, key_secret, webhook_secret
        self._client = httpx.Client(base_url=base_url, auth=(key_id, key_secret), timeout=15, transport=transport)

    def _call(self, method: str, path: str, **kw) -> dict:
        try:
            r = self._client.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise GatewayError() from e
        if r.status_code >= 400:
            try:
                desc = r.json().get("error", {}).get("description")
            except ValueError:
                desc = None
            raise GatewayError(f"Payment service error: {desc}" if desc else GatewayError().message)
        return r.json()

    def create_order(self, amount_paise: int, receipt: str, notes: dict) -> str:
        return self._call("POST", "/orders", json={"amount": amount_paise, "currency": "INR", "receipt": receipt[:40], "notes": notes})["id"]

    def fetch_payment(self, payment_id: str) -> GatewayPayment:
        p = self._call("GET", f"/payments/{payment_id}")
        return GatewayPayment(p["id"], p.get("order_id") or "", int(p["amount"]), p["status"], p.get("method"), p)

    def capture(self, payment_id: str, amount_paise: int) -> GatewayPayment:
        p = self._call("POST", f"/payments/{payment_id}/capture", json={"amount": amount_paise, "currency": "INR"})
        return GatewayPayment(p["id"], p.get("order_id") or "", int(p["amount"]), p["status"], p.get("method"), p)

    def refund(self, payment_id: str, amount_paise: int, notes: dict) -> GatewayRefund:
        r = self._call("POST", f"/payments/{payment_id}/refund", json={"amount": amount_paise, "notes": notes})
        return GatewayRefund(r["id"], r.get("status", "pending"), r)

    def verify_checkout(self, order_id: str, payment_id: str, signature: str) -> bool:
        return checkout_signature_valid(self.key_secret, order_id, payment_id, signature)

    def verify_webhook(self, body: bytes, signature: str | None) -> bool:
        return webhook_signature_valid(self.webhook_secret, body, signature)

    def public_config(self) -> dict:
        return {"gateway": "razorpay", "key_id": self.key_id}


class FakeGateway:
    """Stateless stand-in. A fake payment id carries its own facts (order, amount, method, status) and is
    signed like a real one, so tampering is caught by the same checks as in production."""
    name = "fake"

    def __init__(self, secret: str, webhook_secret: str):
        self.key_secret, self.webhook_secret = secret, webhook_secret

    def create_order(self, amount_paise: int, receipt: str, notes: dict) -> str:
        return f"order_fk{secrets.token_hex(6)}"

    def make_payment(self, order_id: str, amount_paise: int, method: str, success: bool) -> tuple[str, str]:
        """What the fake checkout returns to the browser: (payment id, signature)."""
        pid = f"pay_fk{secrets.token_hex(3)}.{order_id}.{amount_paise}.{method}.{'ok' if success else 'no'}"  # ≤ 64 chars
        return pid, hmac_hex(self.key_secret, f"{order_id}|{pid}")

    def fetch_payment(self, payment_id: str) -> GatewayPayment:
        try:
            _, order_id, amount, method, ok = payment_id.split(".")
            status = {"ok": "captured", "no": "failed"}[ok]
            return GatewayPayment(payment_id, order_id, int(amount), status, method, {"id": payment_id, "fake": True})
        except (ValueError, KeyError):
            raise GatewayError("Payment not found") from None

    def capture(self, payment_id: str, amount_paise: int) -> GatewayPayment:
        return self.fetch_payment(payment_id)

    def refund(self, payment_id: str, amount_paise: int, notes: dict) -> GatewayRefund:
        rid = f"rfnd_fk{secrets.token_hex(7)}"
        return GatewayRefund(rid, "processed", {"id": rid, "amount": amount_paise, "fake": True})

    def verify_checkout(self, order_id: str, payment_id: str, signature: str) -> bool:
        return checkout_signature_valid(self.key_secret, order_id, payment_id, signature)

    def verify_webhook(self, body: bytes, signature: str | None) -> bool:
        return webhook_signature_valid(self.webhook_secret, body, signature)

    def public_config(self) -> dict:
        return {"gateway": "fake", "key_id": "fake"}


_gateway = None


def get_gateway():
    global _gateway
    if _gateway is None:
        if settings.PAYMENT_GATEWAY == "razorpay":
            _gateway = RazorpayGateway(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET, settings.RAZORPAY_WEBHOOK_SECRET,
                                       settings.RAZORPAY_API_BASE)
        else:
            _gateway = FakeGateway(settings.FAKE_GATEWAY_SECRET, settings.FAKE_WEBHOOK_SECRET)
    return _gateway


def set_gateway(gw) -> None:
    """Tests swap the gateway (e.g. a Razorpay client on a mock transport)."""
    global _gateway
    _gateway = gw
