"""Shipping (public delivery info, staff methods / PIN codes / partners / shipments / report), GST invoices and
credit notes (customer downloads, staff register), and returns (customer requests, staff processing)."""
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.clock import store_today
from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_any_permission, require_customer, require_permissions
from app.core.rate_limit import limiter
from app.models.order import Order
from app.models.user import User
from app.schemas.common import PageParams
from app.schemas.fulfilment import (PartnerIn, PincodesIn, ReturnNoteIn, ReturnReceiveIn, ReturnRefundIn, ReturnRejectIn, ReturnRequestIn,
                                    ShipIn, ShipmentEventIn, ShippingMethodIn)
from app.services import invoice_pdf, invoice_service, order_service, return_service, shipping_service
from app.services.product_service import can_view_cost
from app.services.settings_service import get_setting


def _pdf(db: Session, doc) -> Response:
    o = db.get(Order, doc.order_id)
    original = invoice_service.get_document(db, doc.original_invoice_id) if doc.original_invoice_id else None
    body = invoice_pdf.render(doc, o.order_number, o.placed_at, original)
    name = doc.number.replace("/", "-")
    return Response(body, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"',
                                                                 "Cache-Control": "private, no-store"})


# ------------------------------------------------------------------ public delivery info
public = APIRouter(prefix="/store/delivery", tags=["Store · Delivery"])


@public.get("")
def delivery_info(db: Session = Depends(get_db)):
    """Delivery options shown on product pages and the cart (charges include GST)."""
    return {"methods": [shipping_service.method_out(m) for m in shipping_service.active_methods(db)],
            "pickup_enabled": bool(get_setting(db, "shipping", "pickup_enabled")),
            "restrict_to_pincodes": bool(get_setting(db, "shipping", "restrict_to_pincodes")),
            "return_window_days": int(get_setting(db, "returns", "window_days") or 0)}


@public.get("/check")
@limiter.limit("30/minute")
def check_pincode(request: Request, pincode: str = Query(..., max_length=6), method_id: int | None = Query(None, gt=0),
                  db: Session = Depends(get_db)):
    return shipping_service.pincode_check(db, pincode, shipping_service.resolve_method(db, method_id))


# ------------------------------------------------------------------ customer: invoices and returns
account = APIRouter(tags=["Customer · Invoices & returns"])


@account.get("/account/invoices")
def my_documents(params: PageParams = Depends(), user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return invoice_service.list_documents(db, params, user=user)


@account.get("/account/invoices/{doc_id}/pdf")
def my_document_pdf(doc_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return _pdf(db, invoice_service.get_document(db, doc_id, user))


@account.get("/orders/{order_id}/returnable")
def returnable(order_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return return_service.eligibility(db, order_service.get_customer_order(db, user, order_id))


@account.post("/orders/{order_id}/returns", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def request_return(request: Request, order_id: int, data: ReturnRequestIn, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return return_service.return_out(db, return_service.request(db, user, order_id, data))


@account.get("/account/returns")
def my_returns(params: PageParams = Depends(), user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return return_service.customer_returns(db, user, params)


@account.get("/account/returns/{return_id}")
def my_return(return_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return return_service.return_out(db, return_service.get_customer_return(db, user, return_id))


@account.post("/account/returns/{return_id}/cancel")
def cancel_my_return(return_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return return_service.return_out(db, return_service.customer_cancel(db, user, return_id))


# ------------------------------------------------------------------ staff: shipping an order, invoices
orders_guard = require_any_permission("orders.manage", "shipping.manage")
staff_orders = APIRouter(prefix="/admin/orders", tags=["Admin · Orders"])


def _detail(db, o, actor):
    return order_service.detail_out(db, o, staff=True, show_cost=can_view_cost(actor))


@staff_orders.post("/{order_id}/ship")
def ship(order_id: int, data: ShipIn, actor: User = Depends(orders_guard), db: Session = Depends(get_db),
         client: ClientInfo = Depends(get_client_info)):
    return _detail(db, shipping_service.ship(db, order_id, data, actor, client), actor)


@staff_orders.post("/{order_id}/shipment-events")
def shipment_event(order_id: int, data: ShipmentEventIn, actor: User = Depends(orders_guard), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    return _detail(db, shipping_service.add_event(db, order_id, data, actor, client), actor)


@staff_orders.post("/{order_id}/invoice")
def generate_invoice(order_id: int, actor: User = Depends(require_permissions("orders.manage")), db: Session = Depends(get_db)):
    """Issue the tax invoice now (if it isn't issued automatically yet)."""
    o = order_service.lock_order(db, order_id)
    invoice_service.issue_invoice(db, o, actor)
    db.commit()
    return _detail(db, o, actor)


invoices = APIRouter(prefix="/admin/invoices", tags=["Admin · Invoices"])
inv_guard = require_any_permission("orders.manage", "reports.view")


@invoices.get("")
def list_invoices(params: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                  doc_type: Literal["invoice", "credit_note"] | None = None, date_from: date | None = None, date_to: date | None = None,
                  _: User = Depends(inv_guard), db: Session = Depends(get_db)):
    return invoice_service.list_documents(db, params, q=q, doc_type=doc_type, date_from=date_from, date_to=date_to)


@invoices.get("/{doc_id}")
def get_invoice(doc_id: int, _: User = Depends(inv_guard), db: Session = Depends(get_db)):
    doc = invoice_service.get_document(db, doc_id)
    return invoice_service.doc_out(doc, with_lines=True, order_number=db.get(Order, doc.order_id).order_number)


@invoices.get("/{doc_id}/pdf")
def invoice_pdf_download(doc_id: int, _: User = Depends(inv_guard), db: Session = Depends(get_db)):
    return _pdf(db, invoice_service.get_document(db, doc_id))


# ------------------------------------------------------------------ staff: returns
returns_guard = require_permissions("returns.manage")
returns = APIRouter(prefix="/admin/returns", tags=["Admin · Returns"])


@returns.get("")
def list_returns(params: PageParams = Depends(), status_: str | None = Query(None, alias="status",
                 pattern="^(open|requested|approved|rejected|received|refunded|cancelled)$"),
                 q: str | None = Query(None, max_length=100), _: User = Depends(returns_guard), db: Session = Depends(get_db)):
    return return_service.admin_returns(db, params, status_, q)


@returns.get("/{return_id}")
def get_return(return_id: int, _: User = Depends(returns_guard), db: Session = Depends(get_db)):
    return return_service.return_out(db, return_service._get(db, return_id), staff=True)


@returns.post("/{return_id}/approve")
def approve_return(return_id: int, data: ReturnNoteIn, actor: User = Depends(returns_guard), db: Session = Depends(get_db)):
    return return_service.return_out(db, return_service.approve(db, return_id, data.note, actor), staff=True)


@returns.post("/{return_id}/reject")
def reject_return(return_id: int, data: ReturnRejectIn, actor: User = Depends(returns_guard), db: Session = Depends(get_db)):
    return return_service.return_out(db, return_service.reject(db, return_id, data.reason, actor), staff=True)


@returns.post("/{return_id}/receive")
def receive_return(return_id: int, data: ReturnReceiveIn, actor: User = Depends(returns_guard), db: Session = Depends(get_db)):
    return return_service.return_out(db, return_service.receive(db, return_id, data, actor), staff=True)


@returns.post("/{return_id}/refund")
def refund_return(return_id: int, data: ReturnRefundIn, actor: User = Depends(returns_guard), db: Session = Depends(get_db)):
    return return_service.return_out(db, return_service.refund(db, return_id, data, actor), staff=True)


# ------------------------------------------------------------------ staff: shipping setup, shipments, report
ship_guard = require_permissions("shipping.manage")
shipping = APIRouter(prefix="/admin/shipping", tags=["Admin · Shipping"])


@shipping.get("/methods")
def list_methods(_: User = Depends(ship_guard), db: Session = Depends(get_db)):
    return shipping_service.list_methods(db)


@shipping.post("/methods", status_code=status.HTTP_201_CREATED)
def create_method(data: ShippingMethodIn, actor: User = Depends(ship_guard), db: Session = Depends(get_db)):
    return shipping_service.save_method(db, None, data, actor)


@shipping.put("/methods/{method_id}")
def update_method(method_id: int, data: ShippingMethodIn, actor: User = Depends(ship_guard), db: Session = Depends(get_db)):
    return shipping_service.save_method(db, method_id, data, actor)


@shipping.delete("/methods/{method_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_method(method_id: int, actor: User = Depends(ship_guard), db: Session = Depends(get_db)):
    shipping_service.delete_method(db, method_id, actor)


@shipping.get("/pincodes")
def list_pincodes(params: PageParams = Depends(), q: str | None = Query(None, max_length=100), _: User = Depends(ship_guard),
                  db: Session = Depends(get_db)):
    return shipping_service.list_pincodes(db, params, q)


@shipping.post("/pincodes")
def save_pincodes(data: PincodesIn, actor: User = Depends(ship_guard), db: Session = Depends(get_db)):
    return shipping_service.save_pincodes(db, data.pincodes, actor)


@shipping.delete("/pincodes/{pin_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_pincode(pin_id: int, actor: User = Depends(ship_guard), db: Session = Depends(get_db)):
    shipping_service.delete_pincode(db, pin_id, actor)


@shipping.get("/partners")
def list_partners(active: bool = False, _: User = Depends(orders_guard), db: Session = Depends(get_db)):
    return shipping_service.list_partners(db, active)


@shipping.post("/partners", status_code=status.HTTP_201_CREATED)
def create_partner(data: PartnerIn, actor: User = Depends(ship_guard), db: Session = Depends(get_db)):
    return shipping_service.save_partner(db, None, data, actor)


@shipping.put("/partners/{partner_id}")
def update_partner(partner_id: int, data: PartnerIn, actor: User = Depends(ship_guard), db: Session = Depends(get_db)):
    return shipping_service.save_partner(db, partner_id, data, actor)


@shipping.delete("/partners/{partner_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_partner(partner_id: int, actor: User = Depends(ship_guard), db: Session = Depends(get_db)):
    shipping_service.delete_partner(db, partner_id, actor)


@shipping.get("/shipments")
def list_shipments(params: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                   status_: str | None = Query(None, alias="status", pattern="^(shipped|in_transit|out_for_delivery|failed_attempt|delivered|returned_to_origin)$"),
                   partner_id: int | None = Query(None, gt=0), _: User = Depends(orders_guard), db: Session = Depends(get_db)):
    return shipping_service.list_shipments(db, params, q=q, status=status_, partner_id=partner_id)


@shipping.get("/report")
def shipping_report(date_from: date | None = None, date_to: date | None = None, _: User = Depends(ship_guard), db: Session = Depends(get_db)):
    today = store_today()
    return shipping_service.report(db, date_from or today - timedelta(days=29), date_to or today)
