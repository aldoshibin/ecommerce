from pydantic import BaseModel, ConfigDict, Field, field_validator


class PermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    module: str
    description: str | None


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    description: str | None
    is_system: bool
    permissions: list[PermissionOut]
    user_count: int = 0
    locked: bool = False          # Super Admin (always everything) and Customer (never anything)


class RolePermissionsUpdate(BaseModel):
    permission_codes: list[str]


class _RoleText(BaseModel):
    @field_validator("name", "description", check_fields=False)
    @classmethod
    def tidy(cls, v):
        return " ".join(v.split()) if isinstance(v, str) else v


class RoleCreate(_RoleText):
    name: str = Field(min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=255)
    permission_codes: list[str] = []


class RoleUpdate(_RoleText):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=255)


class RoleOption(BaseModel):
    code: str
    name: str
    is_system: bool
