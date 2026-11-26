import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{2,29}$")


def normalise_code(v: str) -> str:
    v = (v or "").strip().upper()
    if not CODE_RE.match(v):
        raise ValueError("3–30 letters, digits, - or _, starting with a letter or digit")
    return v


class CouponIn(BaseModel):
    code: str
    description: str | None = Field(None, max_length=500)
    discount_type: Literal["percentage", "fixed", "free_shipping"]
    discount_value: Decimal = Field(Decimal("0"), ge=0, max_digits=12, decimal_places=2)
    max_discount: Decimal | None = Field(None, gt=0, max_digits=12, decimal_places=2)
    min_purchase: Decimal | None = Field(None, gt=0, max_digits=12, decimal_places=2)
    starts_on: date | None = None
    expires_on: date | None = None
    usage_limit_total: int | None = Field(None, ge=1, le=10_000_000)
    usage_limit_per_customer: int | None = Field(None, ge=1, le=1000)
    first_order_only: bool = False
    members_only: bool = False
    combinable_with_membership: bool = True
    is_active: bool = True
    show_to_customers: bool = False
    product_ids: list[int] = Field(default_factory=list, max_length=500)
    category_ids: list[int] = Field(default_factory=list, max_length=200)
    plan_ids: list[int] = Field(default_factory=list, max_length=50)

    @field_validator("code")
    @classmethod
    def v_code(cls, v):
        return normalise_code(v)

    @field_validator("description")
    @classmethod
    def v_desc(cls, v):
        return (v or "").strip() or None

    @field_validator("product_ids", "category_ids", "plan_ids")
    @classmethod
    def v_ids(cls, v):
        return sorted(set(v))


class CouponUpdate(CouponIn):
    """Full replacement (the form always sends every field); the code itself can't change once used."""


def rule_errors(c: "CouponIn") -> dict[str, str]:
    """Cross-field checks, keyed by the field the message belongs to."""
    e: dict[str, str] = {}
    if c.discount_type == "percentage" and not (Decimal("0") < c.discount_value <= Decimal("100")):
        e["discount_value"] = "A percentage discount must be more than 0 and at most 100"
    if c.discount_type == "fixed" and c.discount_value <= 0:
        e["discount_value"] = "A fixed discount must be more than ₹0"
    if c.discount_type == "free_shipping" and c.discount_value != 0:
        e["discount_value"] = "Free-shipping vouchers have no discount value"
    if c.max_discount is not None and c.discount_type != "percentage":
        e["max_discount"] = "A maximum discount only applies to percentage vouchers"
    if c.starts_on and c.expires_on and c.expires_on < c.starts_on:
        e["expires_on"] = "The expiry date must be on or after the start date"
    if c.usage_limit_total and c.usage_limit_per_customer and c.usage_limit_per_customer > c.usage_limit_total:
        e["usage_limit_per_customer"] = "Can't be more than the total limit"
    return e


class QuoteItem(BaseModel):
    variant_id: int
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)


class QuoteIn(BaseModel):
    items: list[QuoteItem] = Field(default_factory=list, max_length=100)
    coupon_code: str | None = Field(None, max_length=40)
    address_id: int | None = None


class AdminQuoteIn(QuoteIn):
    customer_id: int | None = None           # price as this customer (their membership and voucher history)
    state_code: str | None = Field(None, pattern=r"^\d{2}$")   # delivery state when no address is given
