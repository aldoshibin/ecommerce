"""Cart, checkout, customer orders, payments (incl. the Razorpay webhook) and staff order management."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_customer, require_permissions
from app.core.rate_limit import limiter
from app.models.order import ORDER_STATUSES
from app.models.user import User
from app.schemas.common import PageParams
from app.schemas.order import (CancelIn, CartCouponIn, CartItemIn, CartMergeIn, FakeCheckoutIn, GuestCartIn, PaymentFailedIn, PlaceOrderIn, RefundIn,
                               StatusIn, VerifyPaymentIn)
from app.services import cart_service, order_service, payment_service
from app.services.product_service import can_view_cost

ShipMethod = Literal["delivery", "pickup"]

# ------------------------------------------------------------------ cart
cart = APIRouter(prefix="/cart", tags=["Cart"])


@cart.get("")
def get_cart(address_id: int | None = Query(None, gt=0), shipping_method: ShipMethod = "delivery",
             delivery_method_id: int | None = Query(None, gt=0), user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """The cart, priced right now by the server (membership, voucher, GST, delivery charge)."""
    return cart_service.view(db, user, address_id, shipping_method, delivery_method_id)


@cart.post("/guest")
@limiter.limit("60/minute")
def guest_cart(request: Request, data: GuestCartIn, db: Session = Depends(get_db)):
    """Signed-out visitors keep their cart in the browser; this prices it (same engine as checkout)."""
    return cart_service.guest_view(db, data.items, data.coupon_code)


@cart.put("/items")
def set_item(data: CartItemIn, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return cart_service.set_item(db, user, data.variant_id, data.quantity)


@cart.delete("/items/{variant_id}")
def remove_item(variant_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    from decimal import Decimal  # noqa: PLC0415
    return cart_service.set_item(db, user, variant_id, Decimal("0"))


@cart.post("/merge")
def merge(data: CartMergeIn, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return cart_service.merge(db, user, data.items)


@cart.put("/coupon")
@limiter.limit("20/minute")
def apply_coupon(request: Request, data: CartCouponIn, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return cart_service.set_coupon(db, user, data.code)


@cart.delete("/coupon")
def remove_coupon(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return cart_service.remove_coupon(db, user)


# ------------------------------------------------------------------ checkout and customer orders
orders = APIRouter(tags=["Orders"])


@orders.get("/checkout/options")
def checkout_options(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return order_service.checkout_options(db, user)


@orders.post("/orders", status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def place_order(request: Request, data: PlaceOrderIn, user: User = Depends(require_customer), db: Session = Depends(get_db),
                client: ClientInfo = Depends(get_client_info)):
    o = order_service.place_order(db, user, data, client)
    return order_service.detail_out(db, o)


@orders.get("/orders")
def my_orders(params: PageParams = Depends(), status_: str | None = Query(None, alias="status", pattern="^(active|" + "|".join(ORDER_STATUSES) + ")$"),
              user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return order_service.customer_orders(db, user, params, status_)


@orders.get("/orders/stats")
def my_stats(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return order_service.customer_stats(db, user)


@orders.get("/orders/{order_id}")
def my_order(order_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return order_service.detail_out(db, order_service.get_customer_order(db, user, order_id))


@orders.post("/orders/{order_id}/cancel")
def cancel_my_order(order_id: int, data: CancelIn, user: User = Depends(require_customer), db: Session = Depends(get_db),
                    client: ClientInfo = Depends(get_client_info)):
    order_service.get_customer_order(db, user, order_id)  # ownership check (404 for someone else's)
    o = order_service.lock_order(db, order_id)
    order_service.cancel(db, o, actor_type="customer", actor=user, reason=data.reason, client=client)
    db.commit()
    return order_service.detail_out(db, o)


@orders.post("/orders/{order_id}/pay")
@limiter.limit("20/minute")
def pay_order(request: Request, order_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Open (or reopen) a gateway payment for an order waiting for payment."""
    return payment_service.start_order_payment(db, user, order_id)


@orders.get("/payments")
def my_payments(params: PageParams = Depends(), user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return payment_service.customer_payments(db, user, params)


# ------------------------------------------------------------------ payments
payments = APIRouter(prefix="/payments", tags=["Payments"])


@payments.post("/membership/{membership_id}")
@limiter.limit("20/minute")
def pay_membership(request: Request, membership_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return payment_service.start_membership_payment(db, user, membership_id)


@payments.post("/verify")
@limiter.limit("30/minute")
def verify(request: Request, data: VerifyPaymentIn, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Checkout finished in the browser. The signature is checked and the payment is fetched from the
    gateway before anything is marked paid."""
    return payment_service.verify(db, user, data.razorpay_order_id, data.razorpay_payment_id, data.razorpay_signature)


@payments.post("/failed")
def failed(data: PaymentFailedIn, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return payment_service.report_failure(db, user, data.razorpay_order_id, data.reason, data.razorpay_payment_id)


@payments.post("/fake-checkout")
def fake_checkout(data: FakeCheckoutIn, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    """Only with PAYMENT_GATEWAY=fake (development and tests): stands in for Razorpay's payment window."""
    return payment_service.fake_checkout(db, user, data.gateway_order_id, data.outcome, data.method)


@payments.post("/webhook/razorpay", include_in_schema=False)
async def webhook(request: Request, x_razorpay_signature: str | None = Header(None), x_razorpay_event_id: str | None = Header(None),
                  db: Session = Depends(get_db)):
    body = await request.body()
    return payment_service.handle_webhook(db, body, x_razorpay_signature, x_razorpay_event_id)


# ------------------------------------------------------------------ staff
admin = APIRouter(prefix="/admin/orders", tags=["Admin · Orders"])
guard = require_permissions("orders.manage")


@admin.get("")
def list_orders(params: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                status_: str | None = Query(None, alias="status", pattern="^(" + "|".join(ORDER_STATUSES) + ")$"),
                payment_status: str | None = Query(None, pattern="^(pending|failed|paid|cod_pending|partially_refunded|refunded|void)$"),
                payment_method: Literal["online", "cod"] | None = None, date_from: date | None = None, date_to: date | None = None,
                customer_id: int | None = Query(None, gt=0), attention: bool = False,
                _: User = Depends(guard), db: Session = Depends(get_db)):
    return order_service.admin_list(db, params, q=q, status=status_, payment_status=payment_status, payment_method=payment_method,
                                    date_from=date_from, date_to=date_to, customer_id=customer_id, attention=attention)


@admin.get("/summary")
def summary(_: User = Depends(guard), db: Session = Depends(get_db)):
    return order_service.admin_summary(db)


@admin.get("/{order_id}")
def order_detail(order_id: int, actor: User = Depends(guard), db: Session = Depends(get_db)):
    o = order_service.lock_order(db, order_id)
    db.rollback()
    return order_service.detail_out(db, o, staff=True, show_cost=can_view_cost(actor))


@admin.post("/{order_id}/status")
def change_status(order_id: int, data: StatusIn, actor: User = Depends(guard), db: Session = Depends(get_db),
                  client: ClientInfo = Depends(get_client_info)):
    o = order_service.change_status(db, order_id, data.status, data.note, actor, client)
    return order_service.detail_out(db, o, staff=True, show_cost=can_view_cost(actor))


@admin.post("/{order_id}/cancel")
def cancel_order(order_id: int, data: CancelIn, actor: User = Depends(guard), db: Session = Depends(get_db),
                 client: ClientInfo = Depends(get_client_info)):
    o = order_service.lock_order(db, order_id)
    order_service.cancel(db, o, actor_type="staff", actor=actor, reason=data.reason, client=client)
    db.commit()
    return order_service.detail_out(db, o, staff=True, show_cost=can_view_cost(actor))


@admin.post("/{order_id}/refund")
def refund(order_id: int, data: RefundIn, actor: User = Depends(require_permissions("payments.manage")), db: Session = Depends(get_db)):
    o = payment_service.staff_refund(db, order_id, data, actor)
    return order_service.detail_out(db, o, staff=True, show_cost=can_view_cost(actor))


@admin.post("/{order_id}/clear-attention")
def clear_attention(order_id: int, actor: User = Depends(require_permissions("payments.manage")), db: Session = Depends(get_db)):
    o = order_service.lock_order(db, order_id)
    o.needs_attention = None
    db.commit()
    return order_service.detail_out(db, o, staff=True, show_cost=can_view_cost(actor))


admin_payments = APIRouter(prefix="/admin/payments", tags=["Admin · Payments"])


@admin_payments.get("")
def list_payments(params: PageParams = Depends(), status_: Literal["created", "captured", "failed"] | None = Query(None, alias="status"),
                  gateway: Literal["razorpay", "fake", "cod"] | None = None, q: str | None = Query(None, max_length=100),
                  _: User = Depends(require_permissions("payments.manage")), db: Session = Depends(get_db)):
    return payment_service.admin_payments(db, params, status_, gateway, q)
