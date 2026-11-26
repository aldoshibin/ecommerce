import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.catalog import _clean, _money

PlanDiscountType = Literal["percentage", "fixed"]
ProductDiscountType = Literal["percentage", "fixed", "price"]
PayMethod = Literal["cash", "upi", "card", "bank_transfer", "cheque"]


def _benefits(v: list[str]) -> list[str]:
    out = [" ".join(b.split()) for b in v if b and b.strip()]
    if any(len(b) > 120 for b in out):
        raise ValueError("Each benefit can be at most 120 characters")
    return out


def _check_value(t: str, v: Decimal) -> Decimal:
    if t == "percentage" and v > 100:
        raise ValueError("A percentage discount can't be more than 100")
    return v


class Eligibility(BaseModel):
    min_orders: int = Field(default=0, ge=0, le=10000)
    min_lifetime_spend: Decimal = Decimal("0")
    requires_phone: bool = False

    @field_validator("min_lifetime_spend", mode="before")
    @classmethod
    def v_spend(cls, v):
        return _money(v if v not in (None, "") else "0", "Minimum spend", allow_zero=True)


class PlanIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    code: str | None = Field(default=None, max_length=30)
    description: str | None = Field(default=None, max_length=2000)
    fee: Decimal
    fee_gst_rate: Decimal = Decimal("18")
    duration_days: int = Field(ge=1, le=3650)
    discount_type: PlanDiscountType = "percentage"
    discount_value: Decimal = Decimal("0")
    max_discount_per_order: Decimal | None = None
    status: Literal["active", "inactive"] = "active"
    available_from: date | None = None
    available_to: date | None = None
    renewable: bool = True
    renewal_window_days: int = Field(default=30, ge=0, le=365)
    rank: int = Field(default=1, ge=1, le=100)
    eligibility: Eligibility = Field(default_factory=Eligibility)
    benefits: list[str] = Field(default_factory=list, max_length=10)
    badge_color: str | None = None
    is_recommended: bool = False
    sort_order: int = Field(default=0, ge=0, le=10000)

    @field_validator("name", "description", mode="before")
    @classmethod
    def v_clean(cls, v):
        return _clean(v)

    @field_validator("code", mode="before")
    @classmethod
    def v_code(cls, v):
        v = (v or "").strip().upper()
        if v and not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{1,29}", v):
            raise ValueError("Code: 2–30 letters, numbers, - or _")
        return v or None

    @field_validator("fee", mode="before")
    @classmethod
    def v_fee(cls, v):
        return _money(v, "Fee", allow_zero=True)

    @field_validator("discount_value", mode="before")
    @classmethod
    def v_disc(cls, v):
        return _money(v if v not in (None, "") else "0", "Discount", allow_zero=True)

    @field_validator("max_discount_per_order", mode="before")
    @classmethod
    def v_max(cls, v):
        return _money(v, "Maximum discount") if v not in (None, "") else None

    @field_validator("benefits")
    @classmethod
    def v_benefits(cls, v):
        return _benefits(v)

    @field_validator("badge_color", mode="before")
    @classmethod
    def v_color(cls, v):
        if not v:
            return None
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise ValueError("Use a hex colour like #C9A227")
        return v.upper()

    @model_validator(mode="after")
    def rules(self):
        _check_value(self.discount_type, self.discount_value)
        if self.available_from and self.available_to and self.available_to < self.available_from:
            raise ValueError("'Available to' can't be before 'available from'")
        return self


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    fee: Decimal | None = None
    fee_gst_rate: Decimal | None = None
    duration_days: int | None = Field(default=None, ge=1, le=3650)
    discount_type: PlanDiscountType | None = None
    discount_value: Decimal | None = None
    max_discount_per_order: Decimal | None = None
    status: Literal["active", "inactive"] | None = None
    available_from: date | None = None
    available_to: date | None = None
    renewable: bool | None = None
    renewal_window_days: int | None = Field(default=None, ge=0, le=365)
    rank: int | None = Field(default=None, ge=1, le=100)
    eligibility: Eligibility | None = None
    benefits: list[str] | None = Field(default=None, max_length=10)
    badge_color: str | None = None
    is_recommended: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10000)

    @field_validator("name", "description", mode="before")
    @classmethod
    def v_clean(cls, v):
        return _clean(v)

    @field_validator("fee", mode="before")
    @classmethod
    def v_fee(cls, v):
        return _money(v, "Fee", allow_zero=True) if v is not None else v

    @field_validator("discount_value", mode="before")
    @classmethod
    def v_disc(cls, v):
        return _money(v, "Discount", allow_zero=True) if v is not None else v

    @field_validator("max_discount_per_order", mode="before")
    @classmethod
    def v_max(cls, v):
        return _money(v, "Maximum discount") if v not in (None, "") else None

    @field_validator("benefits")
    @classmethod
    def v_benefits(cls, v):
        return _benefits(v) if v is not None else v

    @field_validator("badge_color", mode="before")
    @classmethod
    def v_color(cls, v):
        if not v:
            return None
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise ValueError("Use a hex colour like #C9A227")
        return v.upper()


class CategoryRuleIn(BaseModel):
    category_id: int
    discount_type: PlanDiscountType
    discount_value: Decimal

    @field_validator("discount_value", mode="before")
    @classmethod
    def v(cls, v):
        return _money(v, "Discount")

    @model_validator(mode="after")
    def pct(self):
        _check_value(self.discount_type, self.discount_value)
        return self


class ProductRuleIn(BaseModel):
    variant_id: int
    discount_type: ProductDiscountType
    discount_value: Decimal

    @field_validator("discount_value", mode="before")
    @classmethod
    def v(cls, v):
        return _money(v, "Value")

    @model_validator(mode="after")
    def pct(self):
        _check_value(self.discount_type, self.discount_value)
        return self


class PurchaseIn(BaseModel):
    plan_id: int


class ActivateIn(BaseModel):
    method: PayMethod
    amount: Decimal
    reference: str | None = Field(default=None, max_length=60)
    note: str | None = Field(default=None, max_length=255)

    @field_validator("amount", mode="before")
    @classmethod
    def v_amount(cls, v):
        return _money(v, "Amount", allow_zero=True)

    @field_validator("reference", "note", mode="before")
    @classmethod
    def v_clean(cls, v):
        return _clean(v)

    @model_validator(mode="after")
    def needs_reference(self):
        if self.method != "cash" and not self.reference:
            raise ValueError("Enter the payment reference (UTR, card slip or cheque number)")
        return self


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=255)
    refund_amount: Decimal | None = None
    refund_method: PayMethod | None = None
    refund_reference: str | None = Field(default=None, max_length=60)

    @field_validator("refund_amount", mode="before")
    @classmethod
    def v_refund(cls, v):
        return _money(v, "Refund", allow_zero=True) if v not in (None, "") else None

    @model_validator(mode="after")
    def method_needed(self):
        if self.refund_amount and self.refund_amount > 0 and not self.refund_method:
            raise ValueError("Choose how the refund is paid")
        return self


class GrantIn(BaseModel):
    user_id: int
    plan_id: int
    note: str = Field(min_length=3, max_length=255)
