"""Registry of every admin-configurable business setting.

The registry is the contract: the seed writes defaults from it, the settings API only accepts
keys defined here, and each value is validated and normalised by its declared type. The
frontend renders the settings forms from this metadata, so adding a setting here is enough
to make it editable.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from email_validator import EmailNotValidError, validate_email

GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
PAN_RE = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")
GST_STATE_CODES = {f"{i:02d}" for i in range(1, 39)} | {"97"}
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_checksum_ok(gstin: str) -> bool:
    """GSTN check-digit algorithm (base-36 weighted sum, alternating factors 1 and 2)."""
    total = 0
    for i, ch in enumerate(gstin[:14]):
        product = _GSTIN_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    check = (36 - total % 36) % 36
    return _GSTIN_CHARS[check] == gstin[14]


GSTIN_EXAMPLE = "29ABCDE1234F1ZW"   # a real-format GSTIN with a correct check digit


def gstin_problem(value: str) -> str | None:
    """Explain exactly what is wrong with a GSTIN (None when it is valid). Same rules as the frontend."""
    v = value.strip().upper()
    if len(v) != 15:
        return f"GSTIN must be exactly 15 characters (you entered {len(v)}), e.g. {GSTIN_EXAMPLE}"
    if not re.fullmatch(r"[0-9A-Z]{15}", v):
        return "GSTIN can only contain letters and digits"
    if not v[:2].isdigit() or v[:2] not in GST_STATE_CODES:
        return "The first 2 characters must be a state code, e.g. 29 for Karnataka"
    if not PAN_RE.fullmatch(v[2:12]):
        return "Characters 3–12 must be the PAN: 5 letters, 4 digits, 1 letter (e.g. ABCDE1234F)"
    if v[12] == "0":
        return "The 13th character must be 1–9 or a letter"
    if v[13] != "Z":
        return f"The 14th character of a GSTIN is always Z (you have {v[13]})"
    if not gstin_checksum_ok(v):
        return "The last character (check digit) doesn't match the rest — please re-check the number"
    return None


def validate_gstin(value: str) -> str:
    problem = gstin_problem(value)
    if problem:
        raise ValueError(problem)
    v = value.strip().upper()
    assert GSTIN_RE.match(v)
    return v


@dataclass(frozen=True)
class SettingDef:
    group: str
    key: str
    type: str  # string | text | bool | int | decimal | decimal_list | string_list | email | phone | gstin | pan | state_code | pincode | choice | image
    default: object
    label: str
    description: str = ""
    public: bool = False
    required: bool = False
    choices: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    min: float | None = None
    max: float | None = None
    max_length: int = 255

    def validate(self, value):
        """Return the normalised value or raise ValueError with a user-facing message."""
        if value is None or (isinstance(value, str) and value.strip() == "" and self.type not in ("bool",)):
            if self.required:
                raise ValueError(f"{self.label} is required")
            return "" if self.type in ("string", "text", "email", "phone", "gstin", "pan", "state_code", "pincode", "image") else None

        t = self.type
        if t == "bool":
            if isinstance(value, bool):
                return value
            raise ValueError(f"{self.label} must be true or false")
        if t == "int":
            if isinstance(value, bool) or not isinstance(value, (int, str)):
                raise ValueError(f"{self.label} must be a whole number")
            try:
                v = int(value)
            except ValueError as e:
                raise ValueError(f"{self.label} must be a whole number") from e
            self._range(v)
            return v
        if t == "decimal":
            try:
                v = Decimal(str(value))
            except InvalidOperation as e:
                raise ValueError(f"{self.label} must be a number") from e
            if not v.is_finite():
                raise ValueError(f"{self.label} must be a number")
            self._range(v)
            return str(v.quantize(Decimal("0.01")))
        if t == "decimal_list":
            items = value if isinstance(value, list) else str(value).split(",")
            out = []
            for item in items:
                item = str(item).strip()
                if not item:
                    continue
                try:
                    d = Decimal(item)
                except InvalidOperation as e:
                    raise ValueError(f"{self.label}: '{item}' is not a number") from e
                if not d.is_finite():
                    raise ValueError(f"{self.label}: '{item}' is not a number")
                self._range(d)
                out.append(d.normalize())
            if self.required and not out:
                raise ValueError(f"{self.label} needs at least one value")
            return [format(d, "f") for d in sorted(set(out))]
        if t == "string_list":
            items = value if isinstance(value, list) else str(value).split(",")
            out, seen = [], set()
            for item in items:
                item = str(item).strip()
                if item and item.lower() not in seen:
                    if len(item) > 20 or not re.fullmatch(r"[A-Za-z][A-Za-z0-9 ._-]*", item):
                        raise ValueError(f"{self.label}: '{item}' is not a valid entry")
                    seen.add(item.lower())
                    out.append(item)
            if self.required and not out:
                raise ValueError(f"{self.label} needs at least one value")
            return out
        if not isinstance(value, str):
            raise ValueError(f"{self.label} must be text")
        v = value.strip()
        if len(v) > self.max_length:
            raise ValueError(f"{self.label} must be at most {self.max_length} characters")
        if t in ("string", "text", "image"):
            return v
        if t == "email":
            try:
                return validate_email(v, check_deliverability=False).normalized.lower()
            except EmailNotValidError as e:
                raise ValueError(f"{self.label} is not a valid email address") from e
        if t == "phone":
            digits = re.sub(r"[\s\-()+]", "", v)
            if not re.fullmatch(r"\d{10,13}", digits):
                raise ValueError(f"{self.label} must be a valid phone number")
            return v
        if t == "gstin":
            return validate_gstin(v)
        if t == "pan":
            v = v.upper()
            if not PAN_RE.match(v):
                raise ValueError("PAN must look like ABCDE1234F")
            return v
        if t == "state_code":
            v = v.zfill(2)
            if v not in GST_STATE_CODES:
                raise ValueError("Invalid GST state code")
            return v
        if t == "pincode":
            if not re.fullmatch(r"[1-9]\d{5}", v):
                raise ValueError("PIN code must be 6 digits")
            return v
        if t == "choice":
            if v not in {c[0] for c in self.choices}:
                raise ValueError(f"{self.label}: choose one of the listed options")
            return v
        raise ValueError(f"Unsupported setting type {t}")

    def _range(self, v):
        if self.min is not None and v < self.min:
            raise ValueError(f"{self.label} must be at least {self.min:g}")
        if self.max is not None and v > self.max:
            raise ValueError(f"{self.label} must be at most {self.max:g}")


GROUPS: dict[str, dict] = {
    "company": {"label": "Company information", "description": "Shown on the website and printed on invoices."},
    "tax": {"label": "Tax configuration", "description": "How GST is applied. Product GST rates are set per product."},
    "pricing": {"label": "Pricing & discounts", "description": "How membership and voucher discounts combine."},
    "shipping": {"label": "Shipping", "description": "Delivery methods, their charges and free-delivery rules, PIN codes and delivery partners are managed under Sales → Shipping."},
    "notifications": {"label": "Notifications", "description": "Which channels are used and who emails come from. What each message says is edited under Sales → Notifications."},
    "returns": {"label": "Returns", "description": "Whether and for how long customers can return delivered items."},
    "payments": {"label": "Payments", "description": "How customers can pay. Gateway keys are set on the server (environment), never here."},
    "storefront": {"label": "Storefront & homepage", "description": "What shoppers see on the website. Banners and pages are managed under Storefront."},
    "registration": {"label": "Customer registration", "description": "Who can sign up and what they must provide."},
    "membership_popup": {"label": "Membership popup", "description": "The popup customers see after signing in."},
    "invoice": {"label": "Invoices", "description": "Numbering and the text printed on invoices."},
    "catalog": {"label": "Catalogue", "description": "Choices offered when creating products."},
    "regional": {"label": "Currency & region", "description": "Currency and time zone used across the store."},
}

_S = SettingDef
SETTINGS: list[SettingDef] = [
    # company
    _S("company", "name", "string", "My Store Pvt Ltd", "Legal company name", public=True, required=True, max_length=150),
    _S("company", "trade_name", "string", "New Supermarket", "Store / trade name", "Shown in the header and emails", public=True, max_length=150),
    _S("company", "logo_url", "image", "", "Logo", "PNG, JPG or WebP, up to 2 MB", public=True),
    _S("company", "gstin", "gstin", "", "GSTIN", "15-character GST registration number"),
    _S("company", "pan", "pan", "", "PAN"),
    _S("company", "state_code", "state_code", "29", "Registered state", "Decides CGST + SGST vs IGST on every order", required=True),
    _S("company", "address", "text", "", "Registered address", public=True, max_length=500),
    _S("company", "city", "string", "", "City", public=True, max_length=100),
    _S("company", "pincode", "pincode", "", "PIN code", public=True),
    _S("company", "email", "email", "", "Support email", public=True),
    _S("company", "phone", "phone", "", "Support phone", public=True, max_length=20),
    # tax
    _S("tax", "allowed_gst_rates", "decimal_list", ["0", "0.25", "3", "5", "18", "40"], "GST rates offered on products (%)",
       "Comma-separated. Defaults follow the GST 2.0 slabs effective 22 Sep 2025; add 12 or 28 if any product still needs them.",
       required=True, min=0, max=100),
    _S("tax", "default_price_includes_gst", "bool", True, "New products: sale value includes GST",
       "Default for new products. Each product can override it."),
    _S("tax", "enforce_mrp_ceiling", "bool", True, "Block sales above MRP",
       "Never charge more than MRP per unit (Legal Metrology). Strongly recommended."),
    _S("tax", "shipping_gst_mode", "choice", "highest_rate", "GST on shipping charges",
       choices=(("highest_rate", "At the highest GST rate in the order"), ("fixed_rate", "At a fixed rate"), ("none", "No GST on shipping"))),
    _S("tax", "shipping_gst_rate", "decimal", "18.00", "Fixed shipping GST rate (%)", "Used only with the fixed-rate option", min=0, max=28),
    _S("tax", "invoice_round_off", "bool", False, "Round invoice total to the nearest rupee"),
    # pricing
    _S("pricing", "allow_voucher_with_membership", "bool", True, "Allow vouchers on top of membership discounts",
       "Individual vouchers can still forbid it"),
    _S("pricing", "non_stack_strategy", "choice", "best_for_customer", "When they can't be combined",
       choices=(("best_for_customer", "Apply whichever saves the customer more"), ("voucher_replaces", "Voucher replaces the membership discount"),
                ("reject_voucher", "Reject the voucher"))),
    # shipping
    _S("shipping", "restrict_to_pincodes", "bool", False, "Deliver only to listed PIN codes",
       "Off: every PIN code in India. On: only the PIN codes listed under Shipping → PIN codes", public=True),
    # notifications
    _S("notifications", "email_enabled", "bool", True, "Send emails", "Order, account and membership emails (and offers to customers who agreed)"),
    _S("notifications", "sms_enabled", "bool", False, "Send SMS", "Needs an SMS provider configured on the server (SMS_BACKEND)"),
    _S("notifications", "sender_name", "string", "", "Email sender name", "Blank = the store name", max_length=80),
    _S("notifications", "reply_to", "email", "", "Reply-to email", "Where customer replies go. Blank = no reply-to"),
    _S("notifications", "expiry_reminder_days", "int", 7, "Remind members before expiry (days)", "0 = no reminder", min=0, max=60),
    # returns
    _S("returns", "window_days", "int", 7, "Return window (days after delivery)", "0 = returns switched off", public=True, min=0, max=90),
    _S("returns", "refund_shipping_on_full_return", "bool", True, "Refund the delivery charge when everything is returned"),
    # payments
    _S("payments", "online_enabled", "bool", True, "Accept online payments (UPI, cards, net banking, wallets)", public=True),
    _S("payments", "cod_enabled", "bool", True, "Accept cash on delivery", public=True),
    _S("payments", "cod_max_order_value", "decimal", "5000.00", "Cash on delivery up to (₹)", "Larger orders must be paid online. 0 = no limit",
       public=True, min=0, max=10_000_000),
    _S("payments", "payment_window_minutes", "int", 30, "Time to complete an online payment (minutes)",
       "Unpaid online orders are cancelled after this and their stock released", min=5, max=1440),
    # storefront
    _S("storefront", "hero_title", "string", "Fresh groceries, honest prices", "Homepage headline", "Shown when no hero banner is live",
       public=True, max_length=120),
    _S("storefront", "hero_subtitle", "text", "Everyday essentials delivered to your door. Members save more on every order.",
       "Homepage sub-heading", public=True, max_length=300),
    _S("storefront", "show_membership_section", "bool", True, "Show the membership section on the homepage", public=True),
    _S("storefront", "show_member_prices", "bool", True, "Show member prices on product cards", "e.g. “Gold members pay ₹1,062”", public=True),
    _S("storefront", "show_out_of_stock", "bool", True, "List out-of-stock products", "They always sort after products in stock", public=True),
    _S("storefront", "low_stock_threshold", "int", 5, "Show “Only N left” at or below", "0 = never", public=True, min=0, max=1000),
    _S("storefront", "products_per_page", "int", 24, "Products per page", public=True, min=8, max=48),
    _S("storefront", "reviews_enabled", "bool", True, "Customers can review products", public=True),
    _S("storefront", "reviews_require_approval", "bool", True, "Reviews appear only after approval"),
    _S("shipping", "pickup_enabled", "bool", True, "Offer “Pick up from store” (free)", public=True),
    # registration
    _S("registration", "enabled", "bool", True, "Allow new customer sign-ups", public=True),
    _S("registration", "require_phone", "bool", False, "Mobile number is mandatory", public=True),
    # popup
    _S("membership_popup", "enabled", "bool", True, "Show the popup after sign-in", public=True),
    _S("membership_popup", "title", "string", "Become a member and save more", "Heading", public=True, max_length=120),
    _S("membership_popup", "message", "text", "Members get exclusive prices on every order.", "Message", public=True, max_length=500),
    _S("membership_popup", "cta_label", "string", "View membership plans", "Button text", public=True, max_length=40),
    _S("membership_popup", "frequency", "choice", "once_per_session", "How often to show", public=True,
       choices=(("once_per_session", "Once per sign-in"), ("once_per_day", "Once a day"), ("once_per_week", "Once a week"))),
    _S("membership_popup", "expiry_reminder_days", "int", 7, "Expiry reminder (days before)", public=True, min=0, max=90),
    _S("membership_popup", "member_title", "string", "Thanks for being a member", "Heading shown to members", public=True, max_length=120),
    _S("membership_popup", "show_to_members", "bool", True, "Also show to active members", "Members see their plan, expiry and renewal option", public=True),
    _S("membership_popup", "theme", "choice", "emerald", "Colour theme", public=True,
       choices=(("emerald", "Emerald (brand)"), ("saffron", "Saffron"), ("midnight", "Midnight"))),
    # invoice
    _S("invoice", "prefix", "string", "INV", "Invoice number prefix", required=True, max_length=10),
    _S("invoice", "generate_on", "choice", "dispatch", "Issue the tax invoice",
       "GST: for goods, the invoice is due when they are removed for delivery",
       choices=(("dispatch", "When the order is shipped or collected"), ("confirmation", "As soon as the order is confirmed"))),
    _S("invoice", "credit_note_prefix", "string", "CN", "Credit note prefix", required=True, max_length=10),
    _S("invoice", "footer_note", "text", "Thank you for shopping with us.", "Footer note", max_length=500),
    _S("invoice", "terms", "text", "", "Terms & conditions", max_length=2000),
    # catalog
    _S("catalog", "units", "string_list", ["pcs", "kg", "g", "l", "ml", "pack", "box", "dozen", "pair"], "Units of measure",
       "Comma-separated list offered on the product form", required=True),
    _S("catalog", "low_stock_default", "int", 5, "Default minimum stock for new products", min=0, max=100000),
    _S("catalog", "max_images_per_product", "int", 10, "Maximum images per product", min=1, max=30),
    # regional
    _S("regional", "currency", "choice", "INR", "Currency", public=True, choices=(("INR", "Indian Rupee (INR)"),)),
    _S("regional", "currency_symbol", "string", "₹", "Currency symbol", public=True, required=True, max_length=5),
    _S("regional", "timezone", "choice", "Asia/Kolkata", "Time zone", public=True, choices=(("Asia/Kolkata", "India (IST)"),)),
]

REGISTRY: dict[tuple[str, str], SettingDef] = {(s.group, s.key): s for s in SETTINGS}


def cross_validate(group: str, values: dict) -> dict[str, str]:
    """Rules that span more than one setting in a group. Returns {key: message}."""
    errors: dict[str, str] = {}
    if group == "company":
        gstin, state = values.get("gstin"), values.get("state_code")
        if gstin and state and gstin[:2] != state:
            errors["gstin"] = f"GSTIN starts with {gstin[:2]} but the registered state code is {state}"
        pan = values.get("pan")
        if gstin and pan and gstin[2:12] != pan:
            errors["pan"] = "PAN does not match characters 3–12 of the GSTIN"
    return errors
