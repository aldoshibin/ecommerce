from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.auth import normalise_phone

# GST state / UT codes (CBIC). 97 = Other Territory.
GST_STATE_CODES = {f"{i:02d}" for i in range(1, 39)} | {"97"}


def _pincode(v: str) -> str:
    v = v.strip()
    if not (len(v) == 6 and v.isdigit() and v[0] != "0"):
        raise ValueError("Enter a valid 6-digit PIN code")
    return v


def _state_code(v: str) -> str:
    v = v.strip().zfill(2)
    if v not in GST_STATE_CODES:
        raise ValueError("Invalid GST state code")
    return v


class AddressBase(BaseModel):
    label: str | None = Field(default=None, max_length=50)
    full_name: str = Field(min_length=2, max_length=150)
    phone: str
    line1: str = Field(min_length=3, max_length=255)
    line2: str | None = Field(default=None, max_length=255)
    landmark: str | None = Field(default=None, max_length=150)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    state_code: str = Field(description="2-digit GST state code, e.g. 29 for Karnataka")
    pincode: str
    country: str = Field(default="IN", min_length=2, max_length=2)
    is_default: bool = False

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v):
        return normalise_phone(v)

    @field_validator("pincode")
    @classmethod
    def check_pincode(cls, v: str) -> str:
        return _pincode(v)

    @field_validator("state_code")
    @classmethod
    def check_state_code(cls, v: str) -> str:
        return _state_code(v)

    @field_validator("country")
    @classmethod
    def upper_country(cls, v: str) -> str:
        return v.upper()


class AddressCreate(AddressBase):
    pass


class AddressUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=50)
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = None
    line1: str | None = Field(default=None, min_length=3, max_length=255)
    line2: str | None = Field(default=None, max_length=255)
    landmark: str | None = Field(default=None, max_length=150)
    city: str | None = Field(default=None, min_length=2, max_length=100)
    state: str | None = Field(default=None, min_length=2, max_length=100)
    state_code: str | None = None
    pincode: str | None = None
    is_default: bool | None = None

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v):
        return normalise_phone(v) if v is not None else v

    @field_validator("pincode")
    @classmethod
    def check_pincode(cls, v):
        return _pincode(v) if v is not None else v

    @field_validator("state_code")
    @classmethod
    def check_state_code(cls, v):
        return _state_code(v) if v is not None else v


class AddressOut(AddressBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime

    # Output is already normalised; skip re-validation of phone formatting.
    @field_validator("phone")
    @classmethod
    def check_phone(cls, v):
        return v
