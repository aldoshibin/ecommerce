from typing import Literal

from pydantic import BaseModel, Field, field_validator


class TemplateIn(BaseModel):
    subject: str | None = Field(None, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    is_active: bool = True
    provider_template_id: str | None = Field(None, max_length=60)


class PreferencesIn(BaseModel):
    marketing_email: bool
    marketing_sms: bool


class CampaignIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=3, max_length=1000)
    link: str | None = Field(None, max_length=255)
    audience: Literal["all", "members", "non_members", "plan"] = "all"
    plan_id: int | None = Field(None, gt=0)
    channels: list[Literal["in_app", "email", "sms"]] = Field(min_length=1, max_length=3)
    sms_template_id: str | None = Field(None, max_length=60)   # DLT / provider template id for promotional SMS

    @field_validator("link")
    @classmethod
    def _link(cls, v):
        v = (v or "").strip() or None
        if v and not (v.startswith("/") and not v.startswith("//") or v.startswith("https://")):
            raise ValueError("Use a page on this site (/shop…) or an https:// link")
        return v
