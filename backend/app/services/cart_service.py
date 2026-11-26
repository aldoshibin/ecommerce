"""Shopping carts for signed-in customers. Guests keep their cart in the browser and it is merged in at
sign-in. A cart holds variants and quantities only; every view is re-priced by the pricing engine."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import FieldErrors, NotFound
from app.models.catalog import Product, ProductVariant
from app.models.order import Cart, CartItem
from app.models.user import User
from app.schemas.coupon import QuoteItem, normalise_code
from app.services import pricing_service
from app.services.product_service import FRACTIONAL_UNITS

MAX_LINES = 100
MAX_QTY = Decimal("999")


def get_cart(db: Session, user: User, lock: bool = False) -> Cart:
    stmt = select(Cart).where(Cart.user_id == user.id)
    if lock:
        stmt = stmt.with_for_update()
    cart = db.execute(stmt).unique().scalar_one_or_none()
    if cart is None:
        cart = Cart(user_id=user.id)
        db.add(cart)
        db.flush()
    return cart


def items_of(cart: Cart) -> list[QuoteItem]:
    return [QuoteItem(variant_id=i.variant_id, quantity=i.quantity) for i in cart.items]


def view(db: Session, user: User, address_id: int | None = None, shipping_method: str = "delivery", delivery_method_id: int | None = None) -> dict:
    cart = get_cart(db, user)
    q = pricing_service.quote(db, user, items_of(cart), cart.coupon_code, address_id=address_id, shipping_method=shipping_method,
                              delivery_method_id=delivery_method_id)
    count = sum((i.quantity for i in cart.items), Decimal("0"))
    return {"items": [{"variant_id": i.variant_id, "quantity": format(i.quantity.normalize(), "f")} for i in cart.items],
            "count": format(count.normalize(), "f"), "lines": len(cart.items), "coupon_code": cart.coupon_code, "quote": decorate(db, q)}


def decorate(db: Session, q: dict) -> dict:
    """Add what the cart page shows besides money: product link, picture and the quantity step."""
    ids = [l["variant_id"] for l in q["lines"]]
    if not ids:
        return q
    variants = {v.id: v for v in db.execute(select(ProductVariant).where(ProductVariant.id.in_(ids))
                                       .options(selectinload(ProductVariant.product).selectinload(Product.images))).unique().scalars()}
    for l in q["lines"]:
        v = variants.get(l["variant_id"])
        if v is None:
            continue
        p = v.product
        img = next((i for i in p.images if i.variant_id == v.id), None) or next(iter(p.images), None)
        l.update({"slug": p.slug, "product_name": p.name, "variant_name": v.name, "image_url": img.thumb_url if img else None,
                  "fractional": p.unit.lower() in FRACTIONAL_UNITS})
    return q


def guest_view(db: Session, items: list[QuoteItem], coupon_code: str | None) -> dict:
    """Price a signed-out visitor's browser cart (nothing is stored)."""
    return {"quote": decorate(db, pricing_service.quote(db, None, items[:MAX_LINES], coupon_code))}


def _sellable_variant(db: Session, variant_id: int) -> ProductVariant:
    v = db.get(ProductVariant, variant_id)
    p = v.product if v else None
    if v is None or p is None or v.deleted_at is not None or p.deleted_at is not None or not v.is_active \
            or p.status != "active" or v.current_price is None:
        raise NotFound("This item isn't available")
    return v


def _available(v: ProductVariant) -> Decimal:
    s = v.stock
    return max((s.quantity - s.reserved_quantity) if s else Decimal("0"), Decimal("0"))


def _check_qty(v: ProductVariant, qty: Decimal) -> None:
    unit = v.product.unit
    if unit.lower() not in FRACTIONAL_UNITS and qty != qty.to_integral_value():
        raise FieldErrors({"quantity": f"Sold in whole {unit}"})
    if qty > MAX_QTY:
        raise FieldErrors({"quantity": f"At most {MAX_QTY} per item"})


def set_item(db: Session, user: User, variant_id: int, quantity: Decimal) -> dict:
    """Set a line to an exact quantity (0 removes it). Can't go above the stock that's free right now."""
    cart = get_cart(db, user, lock=True)
    line = next((i for i in cart.items if i.variant_id == variant_id), None)
    if quantity <= 0:
        if line is not None:
            cart.items.remove(line)
        db.commit()
        return view(db, user)
    v = _sellable_variant(db, variant_id)
    _check_qty(v, quantity)
    avail = _available(v)
    if quantity > avail:
        name = f"{v.product.name}{' – ' + v.name if v.name else ''}"
        raise FieldErrors({"quantity": f"Only {avail.normalize():f} of {name} in stock" if avail > 0 else f"{name} is out of stock"},
                          message="Not enough stock")
    if line is None:
        if len(cart.items) >= MAX_LINES:
            raise FieldErrors({"variant_id": f"A cart can hold up to {MAX_LINES} different items"})
        cart.items.append(CartItem(variant_id=variant_id, quantity=quantity))
    else:
        line.quantity = quantity
    db.commit()
    return view(db, user)


def merge(db: Session, user: User, items: list[QuoteItem]) -> dict:
    """Bring a guest's browser cart into the account at sign-in. Quantities add up, capped at stock;
    items that can't be sold any more are skipped."""
    cart = get_cart(db, user, lock=True)
    by_id = {i.variant_id: i for i in cart.items}
    for it in items[:MAX_LINES]:
        try:
            v = _sellable_variant(db, it.variant_id)
            _check_qty(v, it.quantity)
        except (NotFound, FieldErrors):
            continue
        avail = _available(v)
        line = by_id.get(it.variant_id)
        want = min((line.quantity if line else Decimal("0")) + it.quantity, avail, MAX_QTY)
        if want <= 0:
            continue
        if line:
            line.quantity = want
        elif len(cart.items) < MAX_LINES:
            line = CartItem(variant_id=it.variant_id, quantity=want)
            cart.items.append(line)
            by_id[it.variant_id] = line
    db.commit()
    return view(db, user)


def set_coupon(db: Session, user: User, code: str) -> dict:
    """Apply a voucher only if it works on this cart right now; the reason is shown if it doesn't."""
    try:
        norm = normalise_code(code)
    except ValueError:
        raise FieldErrors({"code": "This voucher code isn't valid"}) from None
    cart = get_cart(db, user, lock=True)
    if not cart.items:
        raise FieldErrors({"code": "Add something to your cart first"})
    q = pricing_service.quote(db, user, items_of(cart), norm)
    v = q["voucher"]
    if v["status"] != "applied":
        db.rollback()
        raise FieldErrors({"code": v["message"] or "This voucher can't be used"}, message=v["message"] or "Voucher not applied")
    cart.coupon_code = norm
    db.commit()
    return view(db, user)


def remove_coupon(db: Session, user: User) -> dict:
    cart = get_cart(db, user, lock=True)
    cart.coupon_code = None
    db.commit()
    return view(db, user)


def clear(cart: Cart) -> None:
    cart.items.clear()
    cart.coupon_code = None
