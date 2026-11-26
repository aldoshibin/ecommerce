from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.settings_registry import GST_STATE_CODES, validate_gstin
from app.schemas.auth import normalise_phone
from app.schemas.catalog import _clean, _money, _qty

PaymentMode = Literal["cash", "bank_transfer", "upi", "cheque", "card"]
AdjustReason = Literal["damaged", "expired", "lost", "found", "count_correction", "other"]


def _not_future(v: date | None, field: str) -> date | None:
    if v and v > date.today():
        raise ValueError(f"{field} can't be in the future")
    return v


def _state(v: str) -> str:
    v = v.strip().zfill(2)
    if v not in GST_STATE_CODES:
        raise ValueError("Invalid GST state code")
    return v


class SupplierIn(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    contact_person: str | None = Field(default=None, max_length=120)
    email: EmailStr | None = None
    phone: str | None = None
    gstin: str | None = None
    state_code: str
    address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=100)
    pincode: str | None = None
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    opening_balance: Decimal = Decimal("0")
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool = True

    @field_validator("name", "contact_person", "address", "city", "notes", mode="before")
    @classmethod
    def clean(cls, v):
        return _clean(v)

    @field_validator("email", mode="before")
    @classmethod
    def v_email(cls, v):
        return v or None

    @field_validator("phone", mode="before")
    @classmethod
    def v_phone(cls, v):
        return normalise_phone(v) if v else None

    @field_validator("gstin", mode="before")
    @classmethod
    def v_gstin(cls, v):
        return validate_gstin(v) if v and str(v).strip() else None

    @field_validator("state_code")
    @classmethod
    def v_state(cls, v):
        return _state(v)

    @field_validator("pincode", mode="before")
    @classmethod
    def v_pin(cls, v):
        v = (v or "").strip()
        if v and not (len(v) == 6 and v.isdigit() and v[0] != "0"):
            raise ValueError("Enter a valid 6-digit PIN code")
        return v or None

    @field_validator("opening_balance", mode="before")
    @classmethod
    def v_opening(cls, v):
        return _money(v if v not in (None, "") else "0", "Opening balance", allow_zero=True)

    @model_validator(mode="after")
    def gstin_matches_state(self):
        if self.gstin and self.gstin[:2] != self.state_code:
            raise ValueError(f"GSTIN starts with {self.gstin[:2]} but the state code is {self.state_code}")
        return self


class SupplierUpdate(SupplierIn):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    state_code: str | None = None
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    opening_balance: Decimal | None = None
    is_active: bool | None = None

    @field_validator("state_code")
    @classmethod
    def v_state(cls, v):
        return _state(v) if v is not None else v

    @model_validator(mode="after")
    def gstin_matches_state(self):
        if self.gstin and self.state_code and self.gstin[:2] != self.state_code:
            raise ValueError(f"GSTIN starts with {self.gstin[:2]} but the state code is {self.state_code}")
        return self


class POItemIn(BaseModel):
    variant_id: int
    quantity: Decimal
    unit_cost: Decimal
    discount: Decimal = Decimal("0")
    gst_rate: Decimal | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def q(cls, v):
        d = _qty(v, "Quantity")
        if d is None or d <= 0:
            raise ValueError("Quantity must be greater than 0")
        return d

    @field_validator("unit_cost", mode="before")
    @classmethod
    def c(cls, v):
        return _money(v, "Unit cost", allow_zero=True)

    @field_validator("discount", mode="before")
    @classmethod
    def d(cls, v):
        return _money(v if v not in (None, "") else "0", "Discount", allow_zero=True)


class POIn(BaseModel):
    supplier_id: int
    order_date: date | None = None
    expected_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    items: list[POItemIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def rules(self):
        ids = [i.variant_id for i in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError("Each product variant can appear only once; change its quantity instead")
        if self.order_date and self.expected_date and self.expected_date < self.order_date:
            raise ValueError("Expected date can't be before the order date")
        return self


class ReceiptItemIn(BaseModel):
    po_item_id: int
    quantity: Decimal
    unit_cost: Decimal | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def q(cls, v):
        d = _qty(v, "Quantity")
        if d is None or d <= 0:
            raise ValueError("Quantity must be greater than 0")
        return d

    @field_validator("unit_cost", mode="before")
    @classmethod
    def c(cls, v):
        return _money(v, "Unit cost", allow_zero=True) if v not in (None, "") else None


class ReceiptIn(BaseModel):
    received_date: date | None = None
    supplier_invoice_no: str | None = Field(default=None, max_length=50)
    supplier_invoice_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)
    items: list[ReceiptItemIn] = Field(min_length=1, max_length=200)

    @field_validator("received_date")
    @classmethod
    def rd(cls, v):
        return _not_future(v, "Received date")

    @field_validator("supplier_invoice_date")
    @classmethod
    def idt(cls, v):
        return _not_future(v, "Invoice date")

    @field_validator("supplier_invoice_no", mode="before")
    @classmethod
    def inv(cls, v):
        return _clean(v)

    @model_validator(mode="after")
    def unique_lines(self):
        ids = [i.po_item_id for i in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError("Each order line can appear only once")
        return self


class ConfirmReceiptIn(BaseModel):
    update_product_cost: bool = True


class PaymentIn(BaseModel):
    supplier_id: int
    purchase_order_id: int | None = None
    amount: Decimal
    mode: PaymentMode
    reference_no: str | None = Field(default=None, max_length=60)
    paid_on: date | None = None
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("amount", mode="before")
    @classmethod
    def amt(cls, v):
        return _money(v, "Amount")

    @field_validator("paid_on")
    @classmethod
    def pd(cls, v):
        return _not_future(v, "Payment date")

    @field_validator("reference_no", "notes", mode="before")
    @classmethod
    def clean(cls, v):
        return _clean(v)

    @model_validator(mode="after")
    def reference_needed(self):
        if self.mode in ("bank_transfer", "upi", "cheque") and not self.reference_no:
            raise ValueError("Enter the transaction / cheque reference for this payment mode")
        return self


class ReturnItemIn(BaseModel):
    po_item_id: int
    quantity: Decimal

    @field_validator("quantity", mode="before")
    @classmethod
    def q(cls, v):
        d = _qty(v, "Quantity")
        if d is None or d <= 0:
            raise ValueError("Quantity must be greater than 0")
        return d


class ReturnIn(BaseModel):
    return_date: date | None = None
    reason: str = Field(min_length=3, max_length=255)
    items: list[ReturnItemIn] = Field(min_length=1, max_length=200)

    @field_validator("return_date")
    @classmethod
    def rd(cls, v):
        return _not_future(v, "Return date")

    @model_validator(mode="after")
    def unique_lines(self):
        ids = [i.po_item_id for i in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError("Each order line can appear only once")
        return self


class AdjustmentIn(BaseModel):
    variant_id: int
    direction: Literal["in", "out"]
    quantity: Decimal
    reason: AdjustReason
    note: str | None = Field(default=None, max_length=255)
    unit_cost: Decimal | None = None

    @field_validator("quantity", mode="before")
    @classmethod
    def q(cls, v):
        d = _qty(v, "Quantity")
        if d is None or d <= 0:
            raise ValueError("Quantity must be greater than 0")
        return d

    @field_validator("unit_cost", mode="before")
    @classmethod
    def c(cls, v):
        return _money(v, "Unit cost", allow_zero=True) if v not in (None, "") else None

    @model_validator(mode="after")
    def rules(self):
        if self.direction == "out" and self.reason == "found":
            raise ValueError("'Found' stock can only be added")
        if self.direction == "in" and self.reason in ("damaged", "expired", "lost"):
            raise ValueError(f"'{self.reason}' stock can only be removed")
        if self.reason in ("other", "count_correction") and not self.note:
            raise ValueError("Add a note explaining this adjustment")
        return self
