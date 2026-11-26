import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.settings_registry import GST_STATE_CODES
from app.models.fulfilment import RETURN_REASONS

PIN_RE = re.compile(r"^[1-9]\d{5}$")
TRACK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-/]{2,59}$")


def _clean(v):
    return v.strip() or None if isinstance(v, str) else v


class ShippingMethodIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(None, max_length=255)
    charge: Decimal = Field(ge=0, le=100_000, max_digits=12, decimal_places=2)          # GST-inclusive
    free_above: Decimal | None = Field(None, ge=0, le=10_000_000, max_digits=12, decimal_places=2)
    days_min: int = Field(2, ge=0, le=60)
    days_max: int = Field(5, ge=0, le=60)
    cod_allowed: bool = True
    is_active: bool = True
    is_default: bool = False
    sort_order: int = Field(0, ge=0, le=1000)

    _c = field_validator("description", mode="before")(_clean)

    @model_validator(mode="after")
    def _days(self):
        if self.days_max < self.days_min:
            raise ValueError("Latest delivery day must be on or after the earliest")
        return self


class PincodeIn(BaseModel):
    pincode: str
    city: str | None = Field(None, max_length=100)
    state_code: str | None = None
    cod_available: bool = True
    extra_days: int = Field(0, ge=0, le=30)
    is_active: bool = True

    @field_validator("pincode")
    @classmethod
    def _pin(cls, v):
        v = v.strip()
        if not PIN_RE.match(v):
            raise ValueError("PIN code must be 6 digits and can't start with 0")
        return v

    @field_validator("state_code")
    @classmethod
    def _state(cls, v):
        v = (v or "").strip() or None
        if v is not None:
            v = v.zfill(2)
            if v not in GST_STATE_CODES:
                raise ValueError("Unknown state code")
        return v

    _c = field_validator("city", mode="before")(_clean)


class PincodesIn(BaseModel):
    pincodes: list[PincodeIn] = Field(min_length=1, max_length=5000)


class PartnerIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    contact_phone: str | None = Field(None, max_length=20)
    contact_email: EmailStr | None = None
    tracking_url: str | None = Field(None, max_length=255)
    notes: str | None = Field(None, max_length=255)
    is_active: bool = True

    _c = field_validator("contact_phone", "notes", "tracking_url", mode="before")(_clean)

    @field_validator("contact_email", mode="before")
    @classmethod
    def _e(cls, v):
        return v.strip() or None if isinstance(v, str) else v

    @field_validator("tracking_url")
    @classmethod
    def _url(cls, v):
        if v is not None:
            if not v.startswith("https://") or " " in v:
                raise ValueError("Must start with https://")
            if "{tracking}" not in v:
                raise ValueError("Put {tracking} where the tracking number goes")
        return v


class ShipIn(BaseModel):
    partner_id: int = Field(gt=0)
    tracking_number: str
    expected_by: date | None = None
    note: str | None = Field(None, max_length=255)

    @field_validator("tracking_number")
    @classmethod
    def _t(cls, v):
        v = v.strip()
        if not TRACK_RE.match(v):
            raise ValueError("3–60 letters, digits, - or /")
        return v

    _c = field_validator("note", mode="before")(_clean)


class ShipmentEventIn(BaseModel):
    status: Literal["in_transit", "out_for_delivery", "failed_attempt", "delivered", "returned_to_origin"]
    location: str | None = Field(None, max_length=120)
    note: str | None = Field(None, max_length=255)
    happened_at: datetime | None = None          # defaults to now

    _c = field_validator("location", "note", mode="before")(_clean)

    @field_validator("happened_at")
    @classmethod
    def _utc(cls, v):
        if v is not None and v.tzinfo is not None:
            v = v.astimezone(timezone.utc).replace(tzinfo=None)
        return v.replace(microsecond=0) if v else v


class ReturnLineIn(BaseModel):
    order_item_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)


class ReturnRequestIn(BaseModel):
    items: list[ReturnLineIn] = Field(min_length=1, max_length=100)
    reason: Literal[RETURN_REASONS]  # type: ignore[valid-type]
    comments: str | None = Field(None, max_length=1000)


class ReturnNoteIn(BaseModel):
    note: str | None = Field(None, max_length=255)


class ReturnRejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=255)


class ReceivedItemIn(BaseModel):
    return_item_id: int = Field(gt=0)
    condition: Literal["resaleable", "damaged"]


class ReturnReceiveIn(BaseModel):
    items: list[ReceivedItemIn] = Field(min_length=1, max_length=100)
    note: str | None = Field(None, max_length=255)


class ReturnRefundIn(BaseModel):
    method: Literal["cash", "upi", "bank_transfer"] | None = None   # only for cash-on-delivery orders
    reference: str | None = Field(None, max_length=100)
