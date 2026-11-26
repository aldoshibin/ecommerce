from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.coupon import QuoteItem


class CartItemIn(BaseModel):
    variant_id: int = Field(gt=0)
    quantity: Decimal = Field(ge=0, le=999, max_digits=10, decimal_places=3)


class CartMergeIn(BaseModel):
    items: list[QuoteItem] = Field(default_factory=list, max_length=100)


class GuestCartIn(BaseModel):
    items: list[QuoteItem] = Field(default_factory=list, max_length=100)
    coupon_code: str | None = Field(None, max_length=40)


class CartCouponIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)


class PlaceOrderIn(BaseModel):
    shipping_method: Literal["delivery", "pickup"] = "delivery"
    delivery_method_id: int | None = Field(None, gt=0)   # home delivery option; default method when omitted
    address_id: int | None = Field(None, gt=0)
    payment_method: Literal["online", "cod"]
    expected_total: Decimal = Field(ge=0, max_digits=14, decimal_places=2)  # what the customer saw; must still match
    note: str | None = Field(None, max_length=500)


class VerifyPaymentIn(BaseModel):
    razorpay_order_id: str = Field(min_length=1, max_length=64)
    razorpay_payment_id: str = Field(min_length=1, max_length=64)
    razorpay_signature: str = Field(min_length=1, max_length=128)


class PaymentFailedIn(BaseModel):
    razorpay_order_id: str = Field(min_length=1, max_length=64)
    razorpay_payment_id: str | None = Field(None, max_length=64)
    reason: str | None = Field(None, max_length=255)


class FakeCheckoutIn(BaseModel):
    gateway_order_id: str = Field(min_length=1, max_length=64)
    outcome: Literal["success", "failure"] = "success"
    method: Literal["upi", "card", "netbanking", "wallet"] = "upi"


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=255)

    @field_validator("reason")
    @classmethod
    def _strip(cls, v):
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Tell us why (at least 3 characters)")
        return v


class StatusIn(BaseModel):
    status: Literal["processing", "packed", "delivered"]   # shipping and delivery updates go through the shipment
    note: str | None = Field(None, max_length=255)


class RefundIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    reason: str = Field(min_length=3, max_length=255)
    method: Literal["cash", "upi", "bank_transfer"] | None = None   # only for cash-on-delivery orders
    reference: str | None = Field(None, max_length=100)
