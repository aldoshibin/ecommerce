import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

MAX_MONEY = Decimal("99999999.99")
SKU_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/]{1,63}$")
HSN_RE = re.compile(r"^(\d{4}|\d{6}|\d{8})$")
ProductStatus = Literal["draft", "active", "inactive"]


def gtin_valid(code: str) -> bool:
    """GS1 check digit for EAN-8, UPC-A (12), EAN-13 and GTIN-14."""
    if not code.isdigit() or len(code) not in (8, 12, 13, 14):
        return False
    digits = [int(c) for c in code]
    body, check = digits[:-1], digits[-1]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def _to_decimal(v, field: str) -> Decimal:
    """Parse user input to Decimal, turning parse failures into validation errors (not 500s)."""
    if isinstance(v, bool):
        raise ValueError(f"{field} must be a number")
    try:
        return Decimal(str(v).strip())
    except (InvalidOperation, ValueError) as e:
        raise ValueError(f"{field} must be a number") from e


def _money(v, field: str, allow_zero: bool = False):
    if v is None:
        return v
    d = _to_decimal(v, field)
    if not d.is_finite():
        raise ValueError(f"{field} must be a number")
    if d.as_tuple().exponent < -2:
        raise ValueError(f"{field} can have at most 2 decimal places")
    if d < 0 or (d == 0 and not allow_zero):
        raise ValueError(f"{field} must be greater than 0" if not allow_zero else f"{field} cannot be negative")
    if d > MAX_MONEY:
        raise ValueError(f"{field} is too large")
    return d


def _qty(v, field: str):
    if v is None:
        return v
    d = _to_decimal(v, field)
    if not d.is_finite() or d < 0:
        raise ValueError(f"{field} cannot be negative")
    if d.as_tuple().exponent < -3:
        raise ValueError(f"{field} can have at most 3 decimal places")
    if d > Decimal("99999999"):
        raise ValueError(f"{field} is too large")
    return d


def _sku(v: str) -> str:
    v = v.strip()
    if not SKU_RE.match(v):
        raise ValueError("SKU must be 2–64 characters: letters, numbers, . _ - /")
    return v.upper()


def _barcode(v):
    v = (v or "").strip()
    if not v:
        return None
    if not gtin_valid(v):
        raise ValueError("Barcode must be a valid EAN-8, UPC-A, EAN-13 or GTIN-14 (check digit)")
    return v


def _attrs(v: dict) -> dict:
    if len(v) > 10:
        raise ValueError("At most 10 attributes per variant")
    out = {}
    for k, val in v.items():
        k, val = " ".join(str(k).split()), " ".join(str(val).split())
        if not k or not val or len(k) > 40 or len(val) > 80:
            raise ValueError("Attribute names and values must be 1–40 / 1–80 characters")
        out[k.lower()] = val
    return out


def _hsn(v):
    if v is None:
        return v
    v = v.strip()
    if not HSN_RE.match(v):
        raise ValueError("HSN code must be 4, 6 or 8 digits")
    return v


def _clean(v):
    if isinstance(v, str):
        v = " ".join(v.split())
        return v or None
    return v


# ------------------------------------------------------------------ categories & brands
class CategoryIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    parent_id: int | None = None
    description: str | None = Field(default=None, max_length=2000)
    sort_order: int = Field(default=0, ge=0, le=100000)
    is_active: bool = True
    default_gst_rate: Decimal | None = None
    default_hsn: str | None = None

    @field_validator("name", "description", mode="before")
    @classmethod
    def clean(cls, v):
        return _clean(v)

    @field_validator("default_hsn", mode="before")
    @classmethod
    def hsn(cls, v):
        return _hsn(v) if v else None


class CategoryUpdate(CategoryIn):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    sort_order: int | None = Field(default=None, ge=0, le=100000)
    is_active: bool | None = None


class BrandIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool = True

    @field_validator("name", "description", mode="before")
    @classmethod
    def clean(cls, v):
        return _clean(v)


class BrandUpdate(BrandIn):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None


# ------------------------------------------------------------------ products
class PriceFields(BaseModel):
    purchase_cost: Decimal | None = None
    sale_value: Decimal
    mrp: Decimal

    @field_validator("purchase_cost", mode="before")
    @classmethod
    def v_cost(cls, v):
        return _money(v, "Purchase cost", allow_zero=True)

    @field_validator("sale_value", mode="before")
    @classmethod
    def v_sale(cls, v):
        return _money(v, "Sale value")

    @field_validator("mrp", mode="before")
    @classmethod
    def v_mrp(cls, v):
        return _money(v, "MRP")

    @model_validator(mode="after")
    def sale_not_above_mrp(self):
        if self.sale_value is not None and self.mrp is not None and self.sale_value > self.mrp:
            raise ValueError("Sale value cannot be higher than MRP")
        return self


class VariantBase(BaseModel):
    sku: str
    barcode: str | None = None
    name: str | None = Field(default=None, max_length=120)
    attributes: dict[str, str] = Field(default_factory=dict)
    is_active: bool = True
    sort_order: int = Field(default=0, ge=0, le=10000)

    @field_validator("sku")
    @classmethod
    def v_sku(cls, v):
        return _sku(v)

    @field_validator("barcode", mode="before")
    @classmethod
    def v_barcode(cls, v):
        return _barcode(v)

    @field_validator("name", mode="before")
    @classmethod
    def v_name(cls, v):
        return _clean(v)

    @field_validator("attributes")
    @classmethod
    def v_attrs(cls, v):
        return _attrs(v)


class VariantCreate(VariantBase, PriceFields):
    opening_stock: Decimal = Decimal("0")

    @field_validator("opening_stock", mode="before")
    @classmethod
    def v_stock(cls, v):
        return _qty(v if v not in (None, "") else 0, "Opening stock")


class VariantUpdate(BaseModel):
    sku: str | None = None
    barcode: str | None = None
    name: str | None = Field(default=None, max_length=120)
    attributes: dict[str, str] | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10000)
    purchase_cost: Decimal | None = None
    sale_value: Decimal | None = None
    mrp: Decimal | None = None
    price_note: str | None = Field(default=None, max_length=255)

    @field_validator("sku")
    @classmethod
    def v_sku(cls, v):
        return _sku(v) if v is not None else v

    @field_validator("barcode", mode="before")
    @classmethod
    def v_barcode(cls, v):
        return _barcode(v) if v is not None else v

    @field_validator("attributes")
    @classmethod
    def v_attrs(cls, v):
        return _attrs(v) if v is not None else v

    @field_validator("name", mode="before")
    @classmethod
    def v_name(cls, v):
        return _clean(v)

    @field_validator("purchase_cost", mode="before")
    @classmethod
    def v_cost(cls, v):
        return _money(v, "Purchase cost", allow_zero=True)

    @field_validator("sale_value", mode="before")
    @classmethod
    def v_sale(cls, v):
        return _money(v, "Sale value")

    @field_validator("mrp", mode="before")
    @classmethod
    def v_mrp(cls, v):
        return _money(v, "MRP")


class ProductBase(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    product_code: str | None = Field(default=None, max_length=50)
    category_id: int
    subcategory_id: int | None = None
    brand_id: int | None = None
    description: str | None = Field(default=None, max_length=20000)
    hsn_code: str
    gst_rate: Decimal
    price_includes_gst: bool | None = None  # None → store default from settings
    unit: str = "pcs"
    weight_grams: Decimal | None = None
    length_mm: Decimal | None = None
    width_mm: Decimal | None = None
    height_mm: Decimal | None = None
    status: ProductStatus = "draft"
    is_featured: bool = False
    is_returnable: bool = True
    min_stock: Decimal | None = None

    @field_validator("name", mode="before")
    @classmethod
    def v_name(cls, v):
        return _clean(v)

    @field_validator("description", mode="before")
    @classmethod
    def v_desc(cls, v):
        return v.strip() or None if isinstance(v, str) else v

    @field_validator("product_code", mode="before")
    @classmethod
    def v_code(cls, v):
        v = (v or "").strip()
        return v.upper() or None

    @field_validator("hsn_code")
    @classmethod
    def v_hsn(cls, v):
        return _hsn(v)

    @field_validator("weight_grams", "length_mm", "width_mm", "height_mm", mode="before")
    @classmethod
    def v_dims(cls, v):
        if v in (None, ""):
            return None
        d = _to_decimal(v, "Value")
        if not d.is_finite() or d <= 0 or d > Decimal("99999999"):
            raise ValueError("Must be a positive number")
        return d

    @field_validator("min_stock", mode="before")
    @classmethod
    def v_min(cls, v):
        return _qty(v, "Minimum stock") if v not in (None, "") else None


class ProductCreate(ProductBase):
    has_variants: bool = False
    variants: list[VariantCreate] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def variant_rules(self):
        if not self.has_variants and len(self.variants) != 1:
            raise ValueError("A product without variants must have exactly one price/SKU entry")
        skus = [v.sku for v in self.variants]
        if len(set(skus)) != len(skus):
            raise ValueError("Each variant needs a different SKU")
        codes = [v.barcode for v in self.variants if v.barcode]
        if len(set(codes)) != len(codes):
            raise ValueError("Each variant needs a different barcode")
        if self.has_variants:
            combos = [tuple(sorted(v.attributes.items())) for v in self.variants]
            if any(not c for c in combos):
                raise ValueError("Every variant needs at least one attribute (e.g. size or colour)")
            if len(set(combos)) != len(combos):
                raise ValueError("Two variants have the same attributes")
        return self


class ProductUpdate(ProductBase):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    category_id: int | None = None
    hsn_code: str | None = None
    gst_rate: Decimal | None = None
    unit: str | None = None
    status: ProductStatus | None = None
    is_featured: bool | None = None
    is_returnable: bool | None = None



class StatusUpdate(BaseModel):
    status: ProductStatus | None = None
    is_featured: bool | None = None


class PricePreviewIn(BaseModel):
    sale_value: Decimal
    mrp: Decimal
    gst_rate: Decimal
    price_includes_gst: bool
    purchase_cost: Decimal | None = None

    @field_validator("sale_value", mode="before")
    @classmethod
    def v_sale(cls, v):
        return _money(v, "Sale value")

    @field_validator("mrp", mode="before")
    @classmethod
    def v_mrp(cls, v):
        return _money(v, "MRP")

    @field_validator("purchase_cost", mode="before")
    @classmethod
    def v_cost(cls, v):
        return _money(v, "Purchase cost", allow_zero=True)


class ImageUpdate(BaseModel):
    alt_text: str | None = Field(default=None, max_length=200)
    is_primary: bool | None = None
    variant_id: int | None = None


class ImageOrder(BaseModel):
    image_ids: list[int] = Field(min_length=1, max_length=100)


class CategoryOut(BaseModel):
    id: int
    parent_id: int | None
    name: str
    slug: str
    description: str | None
    image_url: str | None
    sort_order: int
    is_active: bool
    default_gst_rate: Decimal | None
    default_hsn: str | None
    product_count: int = 0
    children: list["CategoryOut"] = []
    created_at: datetime


class BrandOut(BaseModel):
    id: int
    name: str
    slug: str
    description: str | None
    logo_url: str | None
    is_active: bool
    product_count: int = 0
    created_at: datetime
