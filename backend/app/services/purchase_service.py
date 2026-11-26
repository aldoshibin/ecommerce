"""Suppliers, purchase orders, goods receipts, supplier payments and purchase returns."""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import ClientInfo
from app.core.exceptions import AppError, FieldErrors, NotFound
from app.models.base import utcnow
from app.models.catalog import Product, ProductPrice, ProductVariant
from app.models.purchasing import (
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    PurchaseReturn,
    PurchaseReturnItem,
    Supplier,
    SupplierPayment,
)
from app.models.user import User
from app.pricing.gst import gst_on_exclusive, money, split_intra_state
from app.schemas.common import PageParams, like_term, paginate
from app.schemas.purchasing import PaymentIn, POIn, ReceiptIn, ReturnIn, SupplierIn, SupplierUpdate
from app.services import audit_service, numbering, stock_service
from app.services.catalog_service import allowed_gst_rates
from app.services.product_service import FRACTIONAL_UNITS
from app.services.settings_service import get_setting

ZERO = Decimal("0")
OPEN_PO = ("ordered", "partially_received")


def _s(d):
    return None if d is None else str(d)


# ================================================================== suppliers
def _live_suppliers():
    return select(Supplier).where(Supplier.deleted_at.is_(None))


def get_supplier(db: Session, supplier_id: int) -> Supplier:
    s = db.execute(_live_suppliers().where(Supplier.id == supplier_id)).scalar_one_or_none()
    if s is None:
        raise NotFound("Supplier not found")
    return s


def supplier_balances(db: Session, supplier_ids: list[int]) -> dict[int, dict]:
    if not supplier_ids:
        return {}
    def sums(model, col):
        q = select(model.supplier_id, func.coalesce(func.sum(col), 0)).where(model.supplier_id.in_(supplier_ids))
        if model is PurchaseReceipt:
            q = q.where(PurchaseReceipt.status == "confirmed")
        return dict(db.execute(q.group_by(model.supplier_id)).all())
    purchased = sums(PurchaseReceipt, PurchaseReceipt.total)
    returned = sums(PurchaseReturn, PurchaseReturn.total)
    paid = sums(SupplierPayment, SupplierPayment.amount)
    out = {}
    for s in db.execute(select(Supplier.id, Supplier.opening_balance).where(Supplier.id.in_(supplier_ids))).all():
        p, r, pd = Decimal(purchased.get(s.id, 0)), Decimal(returned.get(s.id, 0)), Decimal(paid.get(s.id, 0))
        out[s.id] = {"opening_balance": _s(s.opening_balance), "purchased": _s(money(p)), "returned": _s(money(r)),
                     "paid": _s(money(pd)), "outstanding": _s(money(Decimal(s.opening_balance) + p - r - pd))}
    return out


def supplier_out(s: Supplier, balance: dict | None = None) -> dict:
    return {"id": s.id, "code": s.code, "name": s.name, "contact_person": s.contact_person, "email": s.email, "phone": s.phone,
            "gstin": s.gstin, "state_code": s.state_code, "address": s.address, "city": s.city, "pincode": s.pincode,
            "payment_terms_days": s.payment_terms_days, "opening_balance": _s(s.opening_balance), "notes": s.notes,
            "is_active": s.is_active, "created_at": s.created_at, "balance": balance}


def list_suppliers(db: Session, params: PageParams, q: str | None, status: str | None, sort: str) -> dict:
    stmt = _live_suppliers()
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(Supplier.name.like(t), Supplier.code.like(t), Supplier.gstin.like(t), Supplier.phone.like(t),
                              Supplier.contact_person.like(t)))
    if status in ("active", "inactive"):
        stmt = stmt.where(Supplier.is_active.is_(status == "active"))
    stmt = stmt.order_by(Supplier.name.desc() if sort == "-name" else Supplier.created_at.desc() if sort == "-created" else Supplier.name.asc())
    page = paginate(db, stmt, params)
    bal = supplier_balances(db, [s.id for s in page["items"]])
    page["items"] = [supplier_out(s, bal.get(s.id)) for s in page["items"]]
    return page


def _supplier_dupes(db: Session, errors: dict, gstin: str | None, name: str | None, exclude: int | None = None):
    if gstin:
        q = select(Supplier.id).where(Supplier.gstin == gstin)
        if exclude:
            q = q.where(Supplier.id != exclude)
        if db.execute(q).first():
            errors["gstin"] = "Another supplier already has this GSTIN"
    if name:
        q = _live_suppliers().where(func.lower(Supplier.name) == name.lower())
        if exclude:
            q = q.where(Supplier.id != exclude)
        if db.execute(q).first():
            errors["name"] = "A supplier with this name already exists"


def create_supplier(db: Session, data: SupplierIn, actor: User, client: ClientInfo) -> Supplier:
    errors: dict = {}
    _supplier_dupes(db, errors, data.gstin, data.name)
    if errors:
        raise FieldErrors(errors, code="duplicate", status_code=409)
    s = Supplier(**data.model_dump(), code=numbering.next_code(db, "SUP"))
    db.add(s)
    db.flush()
    audit_service.record(db, "supplier.created", user_id=actor.id, entity_type="supplier", entity_id=s.id,
                         new_values={"name": s.name, "gstin": s.gstin}, client=client)
    return s


def update_supplier(db: Session, supplier_id: int, data: SupplierUpdate, actor: User, client: ClientInfo) -> Supplier:
    s = get_supplier(db, supplier_id)
    ch = {k: v for k, v in data.model_dump(exclude_unset=True).items()
          if not (k in ("name", "state_code", "payment_terms_days", "opening_balance", "is_active") and v is None)}
    errors: dict = {}
    _supplier_dupes(db, errors, ch.get("gstin"), ch.get("name"), s.id)
    gstin = ch.get("gstin", s.gstin)
    state = ch.get("state_code", s.state_code)
    if gstin and gstin[:2] != state:
        errors["gstin"] = f"GSTIN starts with {gstin[:2]} but the state code is {state}"
    if errors:
        raise FieldErrors(errors)
    old = {}
    for k, v in ch.items():
        if getattr(s, k) != v:
            old[k] = getattr(s, k)
            setattr(s, k, v)
    if old:
        audit_service.record(db, "supplier.updated", user_id=actor.id, entity_type="supplier", entity_id=s.id,
                             old_values={k: _s(v) if isinstance(v, Decimal) else v for k, v in old.items()},
                             new_values={k: _s(getattr(s, k)) if isinstance(getattr(s, k), Decimal) else getattr(s, k) for k in old},
                             client=client)
    db.flush()
    return s


def delete_supplier(db: Session, supplier_id: int, actor: User, client: ClientInfo) -> None:
    s = get_supplier(db, supplier_id)
    if db.execute(select(PurchaseOrder.id).where(PurchaseOrder.supplier_id == s.id)).first() or \
            db.execute(select(SupplierPayment.id).where(SupplierPayment.supplier_id == s.id)).first():
        raise AppError("This supplier has purchase history. Mark it inactive instead.", "has_history", 409)
    s.deleted_at = utcnow()
    s.is_active = False
    s.gstin = None  # free the unique GSTIN
    audit_service.record(db, "supplier.deleted", user_id=actor.id, entity_type="supplier", entity_id=s.id,
                         old_values={"name": s.name}, client=client)


# ================================================================== purchase order maths
def _company_state(db: Session) -> str:
    return str(get_setting(db, "company", "state_code", "29"))


def _line_amounts(qty: Decimal, unit_cost: Decimal, discount: Decimal, rate: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    gross = money(qty * unit_cost)
    taxable = gross - money(discount)
    tax = gst_on_exclusive(taxable, rate)
    return taxable, tax, taxable + tax


def _totals(lines: list[tuple[Decimal, Decimal, Decimal]], interstate: bool) -> dict:
    """lines: (gross, taxable, tax). CGST/SGST are split per line, then summed."""
    taxable = sum((t for _, t, _ in lines), ZERO)
    tax = sum((x for _, _, x in lines), ZERO)
    gross = sum((g for g, _, _ in lines), ZERO)
    if interstate:
        cgst = sgst = ZERO
        igst = tax
    else:
        cgst = sum((split_intra_state(x)[0] for _, _, x in lines), ZERO)
        sgst = tax - cgst
        igst = ZERO
    out = {"subtotal": gross, "discount_total": gross - taxable, "taxable_value": taxable, "cgst": cgst, "sgst": sgst,
           "igst": igst, "total": taxable + tax}
    return {k: money(v) for k, v in out.items()}


def _variant_label(v: ProductVariant) -> str:
    return f"{v.product.name}{' – ' + v.name if v.name else ''} ({v.sku})"


def _build_lines(db: Session, data: POIn) -> list[dict]:
    errors: dict = {}
    rates = set(allowed_gst_rates(db))
    lines = []
    for i, it in enumerate(data.items):
        v = db.get(ProductVariant, it.variant_id)
        if v is None or v.deleted_at is not None or v.product.deleted_at is not None:
            errors[f"items.{i}.variant_id"] = "Product not found"
            continue
        rate = it.gst_rate if it.gst_rate is not None else v.product.gst_rate
        if Decimal(rate) not in rates | {Decimal(v.product.gst_rate)}:
            errors[f"items.{i}.gst_rate"] = "GST rate isn't in the allowed list"
        if v.product.unit.lower() not in FRACTIONAL_UNITS and it.quantity != it.quantity.to_integral_value():
            errors[f"items.{i}.quantity"] = f"Use a whole number for items sold in '{v.product.unit}'"
        gross = money(it.quantity * it.unit_cost)
        if it.discount > gross:
            errors[f"items.{i}.discount"] = "Discount can't be more than the line amount"
        taxable, tax, total = _line_amounts(it.quantity, it.unit_cost, it.discount, Decimal(rate))
        lines.append({"variant": v, "quantity": it.quantity, "unit_cost": it.unit_cost, "discount": money(it.discount),
                      "gst_rate": Decimal(rate), "gross": gross, "taxable_value": taxable, "tax_amount": tax, "line_total": total})
    if errors:
        raise FieldErrors(errors)
    return lines


def preview_po(db: Session, data: POIn) -> dict:
    supplier = get_supplier(db, data.supplier_id)
    interstate = supplier.state_code != _company_state(db)
    lines = _build_lines(db, data)
    totals = _totals([(ln["gross"], ln["taxable_value"], ln["tax_amount"]) for ln in lines], interstate)
    return {"is_interstate": interstate,
            "lines": [{"variant_id": ln["variant"].id, "label": _variant_label(ln["variant"]), "gst_rate": _s(ln["gst_rate"]),
                       "taxable_value": _s(ln["taxable_value"]), "tax_amount": _s(ln["tax_amount"]), "line_total": _s(ln["line_total"])}
                      for ln in lines],
            **{k: _s(v) for k, v in totals.items()}}


# ================================================================== purchase orders
def get_po(db: Session, po_id: int, lock: bool = False) -> PurchaseOrder:
    q = select(PurchaseOrder).where(PurchaseOrder.id == po_id)
    if lock:
        q = q.with_for_update()
    po = db.execute(q).unique().scalar_one_or_none()
    if po is None:
        raise NotFound("Purchase order not found")
    return po


def _po_money(db: Session, po: PurchaseOrder) -> dict:
    received = db.execute(select(func.coalesce(func.sum(PurchaseReceipt.total), 0)).where(
        PurchaseReceipt.purchase_order_id == po.id, PurchaseReceipt.status == "confirmed")).scalar_one()
    returned = db.execute(select(func.coalesce(func.sum(PurchaseReturn.total), 0)).where(PurchaseReturn.purchase_order_id == po.id)).scalar_one()
    paid = db.execute(select(func.coalesce(func.sum(SupplierPayment.amount), 0)).where(SupplierPayment.purchase_order_id == po.id)).scalar_one()
    received, returned, paid = Decimal(received), Decimal(returned), Decimal(paid)
    payable = received - returned
    outstanding = payable - paid
    status = "nothing_due" if payable <= 0 and paid <= 0 else "paid" if outstanding <= 0 else "partial" if paid > 0 else "unpaid"
    return {"received_value": money(received), "returned_value": money(returned), "paid": money(paid),
            "payable": money(payable), "outstanding": money(outstanding), "payment_status": status}


def po_out(db: Session, po: PurchaseOrder, detail: bool = False) -> dict:
    m = _po_money(db, po)
    out = {"id": po.id, "po_number": po.po_number, "status": po.status, "order_date": po.order_date, "expected_date": po.expected_date,
           "supplier": {"id": po.supplier.id, "name": po.supplier.name, "code": po.supplier.code, "gstin": po.supplier.gstin,
                        "state_code": po.supplier.state_code},
           "is_interstate": po.is_interstate, "item_count": len(po.items),
           **{k: _s(getattr(po, k)) for k in ("subtotal", "discount_total", "taxable_value", "cgst", "sgst", "igst", "total")},
           **{k: (_s(v) if isinstance(v, Decimal) else v) for k, v in m.items()},
           "notes": po.notes, "created_at": po.created_at, "ordered_at": po.ordered_at, "closed_at": po.closed_at}
    if detail:
        out["items"] = [{
            "id": it.id, "variant_id": it.variant_id, "sku": it.variant.sku, "product_name": it.variant.product.name,
            "variant_name": it.variant.name, "unit": it.variant.product.unit,
            "quantity_ordered": _s(it.quantity_ordered), "quantity_received": _s(it.quantity_received),
            "quantity_returned": _s(it.quantity_returned),
            "quantity_pending": _s(Decimal(it.quantity_ordered) - Decimal(it.quantity_received)),
            "unit_cost": _s(it.unit_cost), "discount": _s(it.discount), "gst_rate": _s(it.gst_rate),
            "taxable_value": _s(it.taxable_value), "tax_amount": _s(it.tax_amount), "line_total": _s(it.line_total),
        } for it in po.items]
        receipts = db.execute(select(PurchaseReceipt).where(PurchaseReceipt.purchase_order_id == po.id).order_by(PurchaseReceipt.id)).scalars().all()
        out["receipts"] = [receipt_out(r) for r in receipts]
        returns = db.execute(select(PurchaseReturn).where(PurchaseReturn.purchase_order_id == po.id).order_by(PurchaseReturn.id)).scalars().all()
        out["returns"] = [return_out(r) for r in returns]
        payments = db.execute(select(SupplierPayment).where(SupplierPayment.purchase_order_id == po.id).order_by(SupplierPayment.id)).scalars().all()
        out["payments"] = [payment_out(p, po.supplier) for p in payments]
    return out


def list_pos(db: Session, params: PageParams, q=None, supplier_id=None, status=None, date_from=None, date_to=None, sort="-date") -> dict:
    stmt = select(PurchaseOrder).join(Supplier)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(PurchaseOrder.po_number.like(t), Supplier.name.like(t)))
    if supplier_id:
        stmt = stmt.where(PurchaseOrder.supplier_id == supplier_id)
    if status:
        stmt = stmt.where(PurchaseOrder.status.in_(OPEN_PO) if status == "open" else PurchaseOrder.status == status)
    if date_from:
        stmt = stmt.where(PurchaseOrder.order_date >= date_from)
    if date_to:
        stmt = stmt.where(PurchaseOrder.order_date <= date_to)
    order = {"date": PurchaseOrder.order_date.asc(), "-date": PurchaseOrder.order_date.desc(),
             "total": PurchaseOrder.total.asc(), "-total": PurchaseOrder.total.desc()}.get(sort, PurchaseOrder.order_date.desc())
    stmt = stmt.order_by(order, PurchaseOrder.id.desc())
    return paginate(db, stmt, params, lambda po: po_out(db, po))


def _apply_lines(db: Session, po: PurchaseOrder, data: POIn) -> None:
    supplier = get_supplier(db, data.supplier_id)
    if not supplier.is_active:
        raise FieldErrors({"supplier_id": "This supplier is inactive"})
    lines = _build_lines(db, data)
    po.supplier_id = supplier.id
    po.supplier = supplier
    po.is_interstate = supplier.state_code != _company_state(db)
    po.items.clear()
    db.flush()
    for ln in lines:
        po.items.append(PurchaseOrderItem(variant_id=ln["variant"].id, quantity_ordered=ln["quantity"], unit_cost=ln["unit_cost"],
                                          discount=ln["discount"], gst_rate=ln["gst_rate"], taxable_value=ln["taxable_value"],
                                          tax_amount=ln["tax_amount"], line_total=ln["line_total"]))
    for k, v in _totals([(ln["gross"], ln["taxable_value"], ln["tax_amount"]) for ln in lines], po.is_interstate).items():
        setattr(po, k, v)
    po.expected_date = data.expected_date
    po.notes = data.notes


def create_po(db: Session, data: POIn, actor: User, client: ClientInfo) -> PurchaseOrder:
    order_date = data.order_date or date.today()
    po = PurchaseOrder(po_number=numbering.next_number(db, "PO", order_date), order_date=order_date, status="draft",
                       supplier_id=data.supplier_id, created_by=actor.id)
    db.add(po)
    _apply_lines(db, po, data)
    db.flush()
    audit_service.record(db, "purchase_order.created", user_id=actor.id, entity_type="purchase_order", entity_id=po.id,
                         new_values={"po_number": po.po_number, "total": _s(po.total)}, client=client)
    return po


def update_po(db: Session, po_id: int, data: POIn, actor: User, client: ClientInfo) -> PurchaseOrder:
    po = get_po(db, po_id, lock=True)
    if po.status != "draft":
        raise AppError("Only draft purchase orders can be edited", "not_editable", 409)
    old_total = po.total
    if data.order_date:
        po.order_date = data.order_date
    _apply_lines(db, po, data)
    db.flush()
    audit_service.record(db, "purchase_order.updated", user_id=actor.id, entity_type="purchase_order", entity_id=po.id,
                         old_values={"total": _s(old_total)}, new_values={"total": _s(po.total)}, client=client)
    return po


def place_po(db: Session, po_id: int, actor: User, client: ClientInfo) -> PurchaseOrder:
    po = get_po(db, po_id, lock=True)
    if po.status != "draft":
        raise AppError("Only draft purchase orders can be placed", "invalid_status", 409)
    if not po.supplier.is_active:
        raise AppError("This supplier is inactive", "supplier_inactive", 409)
    po.status, po.ordered_at = "ordered", utcnow()
    audit_service.record(db, "purchase_order.placed", user_id=actor.id, entity_type="purchase_order", entity_id=po.id, client=client)
    return po


def cancel_po(db: Session, po_id: int, actor: User, client: ClientInfo, reason: str | None) -> PurchaseOrder:
    po = get_po(db, po_id, lock=True)
    if po.status not in ("draft", "ordered"):
        raise AppError("Only purchase orders with nothing received can be cancelled. Close it instead.", "invalid_status", 409)
    if db.execute(select(SupplierPayment.id).where(SupplierPayment.purchase_order_id == po.id)).first():
        raise AppError("Payments are recorded against this order", "has_payments", 409)
    for r in db.execute(select(PurchaseReceipt).where(PurchaseReceipt.purchase_order_id == po.id)).scalars():
        db.delete(r)  # only drafts can exist here
    po.status, po.closed_at = "cancelled", utcnow()
    audit_service.record(db, "purchase_order.cancelled", user_id=actor.id, entity_type="purchase_order", entity_id=po.id,
                         new_values={"reason": reason} if reason else None, client=client)
    return po


def close_po(db: Session, po_id: int, actor: User, client: ClientInfo, reason: str | None) -> PurchaseOrder:
    po = get_po(db, po_id, lock=True)
    if po.status != "partially_received":
        raise AppError("Only partially received orders can be closed", "invalid_status", 409)
    for r in db.execute(select(PurchaseReceipt).where(PurchaseReceipt.purchase_order_id == po.id, PurchaseReceipt.status == "draft")).scalars():
        db.delete(r)
    po.status, po.closed_at = "closed", utcnow()
    audit_service.record(db, "purchase_order.closed", user_id=actor.id, entity_type="purchase_order", entity_id=po.id,
                         new_values={"reason": reason} if reason else None, client=client)
    return po


def delete_po(db: Session, po_id: int, actor: User, client: ClientInfo) -> None:
    po = get_po(db, po_id, lock=True)
    if po.status != "draft":
        raise AppError("Only drafts can be deleted. Cancel the order instead.", "invalid_status", 409)
    audit_service.record(db, "purchase_order.deleted", user_id=actor.id, entity_type="purchase_order", entity_id=po.id,
                         old_values={"po_number": po.po_number}, client=client)
    db.delete(po)


# ================================================================== goods receipts
def receipt_out(r: PurchaseReceipt) -> dict:
    return {"id": r.id, "grn_number": r.grn_number, "status": r.status, "received_date": r.received_date,
            "supplier_invoice_no": r.supplier_invoice_no, "supplier_invoice_date": r.supplier_invoice_date, "notes": r.notes,
            **{k: _s(getattr(r, k)) for k in ("taxable_value", "cgst", "sgst", "igst", "total")},
            "confirmed_at": r.confirmed_at,
            "items": [{"id": i.id, "po_item_id": i.po_item_id, "variant_id": i.variant_id, "quantity": _s(i.quantity),
                       "unit_cost": _s(i.unit_cost), "gst_rate": _s(i.gst_rate), "taxable_value": _s(i.taxable_value),
                       "tax_amount": _s(i.tax_amount), "line_total": _s(i.line_total)} for i in r.items]}


def _check_receipt_lines(po: PurchaseOrder, items, *, exclude_receipt: PurchaseReceipt | None = None) -> dict:
    by_id = {it.id: it for it in po.items}
    errors = {}
    for n, line in enumerate(items):
        it = by_id.get(line.po_item_id)
        if it is None:
            errors[f"items.{n}.po_item_id"] = "This line isn't on the purchase order"
            continue
        pending = Decimal(it.quantity_ordered) - Decimal(it.quantity_received)
        if Decimal(line.quantity) > pending:
            errors[f"items.{n}.quantity"] = f"Only {pending.normalize()} still to receive for {it.variant.sku}"
        unit = it.variant.product.unit.lower()
        if unit not in FRACTIONAL_UNITS and Decimal(line.quantity) != Decimal(line.quantity).to_integral_value():
            errors[f"items.{n}.quantity"] = f"Use a whole number for items sold in '{unit}'"
    return errors


def create_receipt(db: Session, po_id: int, data: ReceiptIn, actor: User, client: ClientInfo) -> PurchaseReceipt:
    po = get_po(db, po_id, lock=True)
    if po.status not in OPEN_PO:
        raise AppError("Goods can only be received against a placed order", "invalid_status", 409)
    errors = _check_receipt_lines(po, data.items)
    if errors:
        raise FieldErrors(errors)
    by_id = {it.id: it for it in po.items}
    received = data.received_date or date.today()
    r = PurchaseReceipt(grn_number=numbering.next_number(db, "GRN", received), purchase_order_id=po.id, supplier_id=po.supplier_id,
                        status="draft", received_date=received, supplier_invoice_no=data.supplier_invoice_no,
                        supplier_invoice_date=data.supplier_invoice_date, notes=data.notes, created_by=actor.id)
    lines = []
    for line in data.items:
        it = by_id[line.po_item_id]
        # net unit cost after the PO line discount, unless the invoice says otherwise
        unit = line.unit_cost if line.unit_cost is not None else money(Decimal(it.taxable_value) / Decimal(it.quantity_ordered))
        taxable, tax, total = _line_amounts(line.quantity, unit, ZERO, Decimal(it.gst_rate))
        r.items.append(PurchaseReceiptItem(po_item_id=it.id, variant_id=it.variant_id, quantity=line.quantity, unit_cost=unit,
                                           gst_rate=it.gst_rate, taxable_value=taxable, tax_amount=tax, line_total=total))
        lines.append((taxable, taxable, tax))
    t = _totals(lines, po.is_interstate)
    for k in ("taxable_value", "cgst", "sgst", "igst", "total"):
        setattr(r, k, t[k])
    db.add(r)
    db.flush()
    audit_service.record(db, "purchase_receipt.drafted", user_id=actor.id, entity_type="purchase_order", entity_id=po.id,
                         new_values={"grn_number": r.grn_number, "total": _s(r.total)}, client=client)
    return r


def _get_receipt(db: Session, po: PurchaseOrder, receipt_id: int) -> PurchaseReceipt:
    r = db.execute(select(PurchaseReceipt).where(PurchaseReceipt.id == receipt_id, PurchaseReceipt.purchase_order_id == po.id)
                   .with_for_update()).scalar_one_or_none()
    if r is None:
        raise NotFound("Goods receipt not found")
    return r


def confirm_receipt(db: Session, po_id: int, receipt_id: int, update_product_cost: bool, actor: User, client: ClientInfo) -> PurchaseReceipt:
    po = get_po(db, po_id, lock=True)
    r = _get_receipt(db, po, receipt_id)
    if r.status != "draft":
        raise AppError("This receipt is already confirmed", "already_confirmed", 409)
    if po.status not in OPEN_PO:
        raise AppError("The purchase order is no longer open", "invalid_status", 409)
    # quantities may have changed since the draft (another receipt confirmed meanwhile) — check again under lock
    errors = _check_receipt_lines(po, r.items)
    if errors:
        raise FieldErrors(errors, message="Quantities changed since this draft was saved")
    by_id = {it.id: it for it in po.items}
    stocks = stock_service.lock_stock(db, [i.variant_id for i in r.items])
    now = utcnow()
    for i in r.items:
        it = by_id[i.po_item_id]
        stock_service.post(db, stocks[i.variant_id], it.variant, i.quantity, "purchase_receipt", actor, unit_cost=i.unit_cost,
                           reference_type="purchase_receipt", reference_id=r.id, note=f"{r.grn_number} / {po.po_number}")
        it.quantity_received = Decimal(it.quantity_received) + Decimal(i.quantity)
        if update_product_cost:
            cur = db.execute(select(ProductPrice).where(ProductPrice.variant_id == i.variant_id, ProductPrice.effective_to.is_(None))
                             .with_for_update()).scalar_one_or_none()
            if cur is not None and Decimal(cur.purchase_cost) != Decimal(i.unit_cost):
                cur.effective_to = now
                db.add(ProductPrice(variant_id=i.variant_id, purchase_cost=i.unit_cost, sale_value=cur.sale_value, mrp=cur.mrp,
                                    effective_from=now, created_by=actor.id, note=f"Cost from {r.grn_number}"))
        p = db.get(Product, it.variant.product_id)
        p.updated_at = now
    fully = all(Decimal(it.quantity_received) >= Decimal(it.quantity_ordered) for it in po.items)
    po.status = "received" if fully else "partially_received"
    r.status, r.confirmed_at, r.confirmed_by = "confirmed", now, actor.id
    db.flush()
    audit_service.record(db, "purchase_receipt.confirmed", user_id=actor.id, entity_type="purchase_order", entity_id=po.id,
                         new_values={"grn_number": r.grn_number, "total": _s(r.total), "po_status": po.status}, client=client)
    return r


def delete_receipt(db: Session, po_id: int, receipt_id: int, actor: User, client: ClientInfo) -> None:
    po = get_po(db, po_id, lock=True)
    r = _get_receipt(db, po, receipt_id)
    if r.status != "draft":
        raise AppError("Confirmed receipts can't be deleted. Record a purchase return instead.", "already_confirmed", 409)
    audit_service.record(db, "purchase_receipt.deleted", user_id=actor.id, entity_type="purchase_order", entity_id=po.id,
                         old_values={"grn_number": r.grn_number}, client=client)
    db.delete(r)


# ================================================================== payments
def payment_out(p: SupplierPayment, supplier: Supplier | None = None) -> dict:
    return {"id": p.id, "payment_number": p.payment_number, "supplier_id": p.supplier_id,
            "supplier_name": supplier.name if supplier else None, "purchase_order_id": p.purchase_order_id,
            "amount": _s(p.amount), "mode": p.mode, "reference_no": p.reference_no, "paid_on": p.paid_on, "notes": p.notes,
            "created_at": p.created_at}


def record_payment(db: Session, data: PaymentIn, actor: User, client: ClientInfo) -> SupplierPayment:
    supplier = get_supplier(db, data.supplier_id)
    if data.purchase_order_id:
        po = get_po(db, data.purchase_order_id, lock=True)
        if po.supplier_id != supplier.id:
            raise FieldErrors({"purchase_order_id": "This order belongs to a different supplier"})
        if po.status in ("draft", "cancelled"):
            raise FieldErrors({"purchase_order_id": "Payments can't be recorded against a draft or cancelled order"})
        outstanding = _po_money(db, po)["outstanding"]
        if data.amount > outstanding:
            raise FieldErrors({"amount": f"Only ₹{max(outstanding, ZERO)} is outstanding on {po.po_number} (received goods less returns and payments)"})
    paid_on = data.paid_on or date.today()
    p = SupplierPayment(payment_number=numbering.next_number(db, "PAY", paid_on), supplier_id=supplier.id,
                        purchase_order_id=data.purchase_order_id, amount=data.amount, mode=data.mode,
                        reference_no=data.reference_no, paid_on=paid_on, notes=data.notes, created_by=actor.id)
    db.add(p)
    db.flush()
    audit_service.record(db, "supplier_payment.recorded", user_id=actor.id, entity_type="supplier", entity_id=supplier.id,
                         new_values={"payment_number": p.payment_number, "amount": _s(p.amount), "po": data.purchase_order_id},
                         client=client)
    return p


def list_payments(db: Session, params: PageParams, supplier_id=None, date_from=None, date_to=None, q=None) -> dict:
    stmt = select(SupplierPayment, Supplier).join(Supplier, Supplier.id == SupplierPayment.supplier_id)
    if supplier_id:
        stmt = stmt.where(SupplierPayment.supplier_id == supplier_id)
    if date_from:
        stmt = stmt.where(SupplierPayment.paid_on >= date_from)
    if date_to:
        stmt = stmt.where(SupplierPayment.paid_on <= date_to)
    if q:
        t = like_term(q)
        stmt = stmt.where(or_(SupplierPayment.payment_number.like(t), SupplierPayment.reference_no.like(t), Supplier.name.like(t)))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(SupplierPayment.paid_on.desc(), SupplierPayment.id.desc())
                      .limit(params.page_size).offset((params.page - 1) * params.page_size)).all()
    return {"items": [payment_out(p, s) for p, s in rows], "total": total, "page": params.page, "page_size": params.page_size,
            "pages": (total + params.page_size - 1) // params.page_size if total else 0}


# ================================================================== purchase returns
def return_out(r: PurchaseReturn) -> dict:
    return {"id": r.id, "return_number": r.return_number, "return_date": r.return_date, "reason": r.reason,
            **{k: _s(getattr(r, k)) for k in ("taxable_value", "cgst", "sgst", "igst", "total")},
            "items": [{"po_item_id": i.po_item_id, "variant_id": i.variant_id, "quantity": _s(i.quantity), "unit_cost": _s(i.unit_cost),
                       "line_total": _s(i.line_total)} for i in r.items]}


def create_return(db: Session, po_id: int, data: ReturnIn, actor: User, client: ClientInfo) -> PurchaseReturn:
    po = get_po(db, po_id, lock=True)
    if po.status in ("draft", "cancelled"):
        raise AppError("Nothing has been received on this order", "invalid_status", 409)
    by_id = {it.id: it for it in po.items}
    errors = {}
    for n, line in enumerate(data.items):
        it = by_id.get(line.po_item_id)
        if it is None:
            errors[f"items.{n}.po_item_id"] = "This line isn't on the purchase order"
            continue
        returnable = Decimal(it.quantity_received) - Decimal(it.quantity_returned)
        if line.quantity > returnable:
            errors[f"items.{n}.quantity"] = f"Only {returnable.normalize()} of {it.variant.sku} can be returned"
    if errors:
        raise FieldErrors(errors)
    rdate = data.return_date or date.today()
    ret = PurchaseReturn(return_number=numbering.next_number(db, "PRN", rdate), purchase_order_id=po.id, supplier_id=po.supplier_id,
                         return_date=rdate, reason=data.reason, created_by=actor.id)
    stocks = stock_service.lock_stock(db, [by_id[x.po_item_id].variant_id for x in data.items])
    lines = []
    for line in data.items:
        it = by_id[line.po_item_id]
        # value the debit note at what was actually paid: average received cost for this line
        rec_q, rec_v = db.execute(select(func.coalesce(func.sum(PurchaseReceiptItem.quantity), 0), func.coalesce(func.sum(PurchaseReceiptItem.taxable_value), 0))
                                  .join(PurchaseReceipt).where(PurchaseReceiptItem.po_item_id == it.id, PurchaseReceipt.status == "confirmed")).one()
        unit = money(Decimal(rec_v) / Decimal(rec_q)) if rec_q else money(Decimal(it.unit_cost))
        taxable, tax, total = _line_amounts(line.quantity, unit, ZERO, Decimal(it.gst_rate))
        ret.items.append(PurchaseReturnItem(po_item_id=it.id, variant_id=it.variant_id, quantity=line.quantity, unit_cost=unit,
                                            gst_rate=it.gst_rate, taxable_value=taxable, tax_amount=tax, line_total=total))
        lines.append((taxable, taxable, tax))
        stock_service.post(db, stocks[it.variant_id], it.variant, -line.quantity, "purchase_return", actor,
                           reference_type="purchase_return", reference_id=po.id, note=f"{ret.return_number}: {data.reason}",
                           label=_variant_label(it.variant))
        it.quantity_returned = Decimal(it.quantity_returned) + line.quantity
    t = _totals(lines, po.is_interstate)
    for k in ("taxable_value", "cgst", "sgst", "igst", "total"):
        setattr(ret, k, t[k])
    db.add(ret)
    db.flush()
    audit_service.record(db, "purchase_return.created", user_id=actor.id, entity_type="purchase_order", entity_id=po.id,
                         new_values={"return_number": ret.return_number, "total": _s(ret.total), "reason": data.reason}, client=client)
    return ret


def supplier_detail(db: Session, supplier_id: int) -> dict:
    s = get_supplier(db, supplier_id)
    out = supplier_out(s, supplier_balances(db, [s.id]).get(s.id))
    pos = db.execute(select(PurchaseOrder).where(PurchaseOrder.supplier_id == s.id).order_by(PurchaseOrder.order_date.desc(), PurchaseOrder.id.desc()).limit(20)).scalars().all()
    out["recent_orders"] = [po_out(db, po) for po in pos]
    pays = db.execute(select(SupplierPayment).where(SupplierPayment.supplier_id == s.id).order_by(SupplierPayment.paid_on.desc(), SupplierPayment.id.desc()).limit(20)).scalars().all()
    out["recent_payments"] = [payment_out(p, s) for p in pays]
    return out

