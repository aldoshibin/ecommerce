from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator


def _clean(v):
    v = (v or "").strip()
    return v or None


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    title: str | None = Field(None, max_length=120)
    body: str | None = Field(None, max_length=2000)

    @field_validator("title", "body")
    @classmethod
    def v_text(cls, v):
        return _clean(v)


class ModerateIn(BaseModel):
    action: Literal["approve", "reject", "delete"]
    reason: str | None = Field(None, max_length=255)


class BannerIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    subtitle: str | None = Field(None, max_length=255)
    link_url: str | None = Field(None, max_length=255)
    cta_label: str | None = Field(None, max_length=40)
    placement: Literal["hero", "strip"] = "hero"
    theme: Literal["light", "dark"] = "light"
    sort_order: int = Field(0, ge=0, le=999)
    is_active: bool = True
    starts_on: date | None = None
    ends_on: date | None = None

    @field_validator("title")
    @classmethod
    def v_title(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Enter a title")
        return v

    @field_validator("subtitle", "cta_label")
    @classmethod
    def v_opt(cls, v):
        return _clean(v)

    @field_validator("link_url")
    @classmethod
    def v_link(cls, v):
        """Only links within this site (/shop…) or https:// — never javascript:, data: and the like."""
        v = _clean(v)
        if v is None:
            return None
        if not (v.startswith("/") and not v.startswith("//")) and not v.lower().startswith("https://"):
            raise ValueError("Use a path on this site (e.g. /shop) or a full https:// link")
        return v


class PageIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field("", max_length=50_000)
    is_published: bool = True

    @field_validator("title")
    @classmethod
    def v_title(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Enter a title")
        return v
