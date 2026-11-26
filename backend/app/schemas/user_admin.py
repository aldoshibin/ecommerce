from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.schemas.address import AddressOut
from app.schemas.auth import normalise_phone, validate_password_strength

StaffRole = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=50)]  # a role code (built-in or custom)


class _Name(BaseModel):
    @field_validator("full_name", check_fields=False)
    @classmethod
    def clean_name(cls, v):
        if v is None:
            return v
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Name is too short")
        return v

    @field_validator("phone", check_fields=False)
    @classmethod
    def clean_phone(cls, v):
        return normalise_phone(v) if v else None


class StaffCreate(_Name):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    phone: str | None = None
    role: StaffRole = "admin"
    password: str = Field(max_length=128)

    @field_validator("email")
    @classmethod
    def lower(cls, v):
        return v.lower()

    @field_validator("password")
    @classmethod
    def strong(cls, v):
        return validate_password_strength(v)


class StaffUpdate(_Name):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = None
    role: StaffRole | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    new_password: str = Field(max_length=128)

    @field_validator("new_password")
    @classmethod
    def strong(cls, v):
        return validate_password_strength(v)


class StaffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    phone: str | None
    role: str
    role_name: str
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, u) -> "StaffOut":
        return cls(id=u.id, full_name=u.full_name, email=u.email, phone=u.phone, role=u.role_code, role_name=u.role.name,
                   is_active=u.is_active, last_login_at=u.last_login_at, created_at=u.created_at)


class CustomerOut(BaseModel):
    id: int
    full_name: str
    email: str
    phone: str | None
    is_active: bool
    is_email_verified: bool
    is_phone_verified: bool
    last_login_at: datetime | None
    created_at: datetime


class CustomerDetail(CustomerOut):
    gstin: str | None
    addresses: list[AddressOut]
    # Order/membership statistics are added in later phases.


class CustomerStatusUpdate(BaseModel):
    is_active: bool
    reason: str | None = Field(default=None, max_length=255)


class AuditLogOut(BaseModel):
    id: int
    action: str
    entity_type: str | None
    entity_id: str | None
    old_values: dict | None
    new_values: dict | None
    ip_address: str | None
    user_agent: str | None
    created_at: datetime
    actor_id: int | None
    actor_name: str | None
    actor_email: str | None
