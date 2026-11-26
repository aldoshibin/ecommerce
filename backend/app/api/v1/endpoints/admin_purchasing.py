from datetime import date
from typing import Literal

from fastapi import APIRouter, Body, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import ClientInfo, get_client_info, require_permissions
from app.models.user import User
from app.schemas.common import PageParams
from app.schemas.purchasing import ConfirmReceiptIn, PaymentIn, POIn, ReceiptIn, ReturnIn, SupplierIn, SupplierUpdate
from app.services import purchase_service as ps

router = APIRouter(prefix="/admin", tags=["Admin · Purchasing"])
guard = require_permissions("purchases.manage")


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=255)


def _po(db: Session, po_id: int) -> dict:
    db.expire_all()
    return ps.po_out(db, ps.get_po(db, po_id), detail=True)


# ------------------------------------------------------------------ suppliers
@router.get("/suppliers")
def list_suppliers(params: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                   status_: Literal["active", "inactive"] | None = Query(None, alias="status"), sort: str = "name",
                   _: User = Depends(guard), db: Session = Depends(get_db)):
    return ps.list_suppliers(db, params, q, status_, sort)


@router.post("/suppliers", status_code=status.HTTP_201_CREATED)
def create_supplier(data: SupplierIn, actor: User = Depends(guard), db: Session = Depends(get_db),
                    client: ClientInfo = Depends(get_client_info)):
    s = ps.create_supplier(db, data, actor, client)
    db.commit()
    return ps.supplier_detail(db, s.id)


@router.get("/suppliers/{supplier_id}")
def get_supplier(supplier_id: int, _: User = Depends(guard), db: Session = Depends(get_db)):
    return ps.supplier_detail(db, supplier_id)


@router.patch("/suppliers/{supplier_id}")
def update_supplier(supplier_id: int, data: SupplierUpdate, actor: User = Depends(guard), db: Session = Depends(get_db),
                    client: ClientInfo = Depends(get_client_info)):
    ps.update_supplier(db, supplier_id, data, actor, client)
    db.commit()
    return ps.supplier_detail(db, supplier_id)


@router.delete("/suppliers/{supplier_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_supplier(supplier_id: int, actor: User = Depends(guard), db: Session = Depends(get_db),
                    client: ClientInfo = Depends(get_client_info)):
    ps.delete_supplier(db, supplier_id, actor, client)
    db.commit()


# ------------------------------------------------------------------ purchase orders
@router.get("/purchase-orders")
def list_pos(params: PageParams = Depends(), q: str | None = Query(None, max_length=100), supplier_id: int | None = None,
             status_: Literal["draft", "ordered", "partially_received", "received", "cancelled", "closed", "open"] | None = Query(None, alias="status"),
             date_from: date | None = None, date_to: date | None = None, sort: str = "-date",
             _: User = Depends(guard), db: Session = Depends(get_db)):
    return ps.list_pos(db, params, q, supplier_id, status_, date_from, date_to, sort)


@router.post("/purchase-orders/preview")
def preview_po(data: POIn, _: User = Depends(guard), db: Session = Depends(get_db)):
    """Line and order totals with GST (CGST+SGST or IGST) calculated by the server, without saving."""
    return ps.preview_po(db, data)


@router.post("/purchase-orders", status_code=status.HTTP_201_CREATED)
def create_po(data: POIn, actor: User = Depends(guard), db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    po = ps.create_po(db, data, actor, client)
    db.commit()
    return _po(db, po.id)


@router.get("/purchase-orders/{po_id}")
def get_po(po_id: int, _: User = Depends(guard), db: Session = Depends(get_db)):
    return ps.po_out(db, ps.get_po(db, po_id), detail=True)


@router.put("/purchase-orders/{po_id}")
def update_po(po_id: int, data: POIn, actor: User = Depends(guard), db: Session = Depends(get_db),
              client: ClientInfo = Depends(get_client_info)):
    ps.update_po(db, po_id, data, actor, client)
    db.commit()
    return _po(db, po_id)


@router.delete("/purchase-orders/{po_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_po(po_id: int, actor: User = Depends(guard), db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    ps.delete_po(db, po_id, actor, client)
    db.commit()


@router.post("/purchase-orders/{po_id}/place")
def place_po(po_id: int, actor: User = Depends(guard), db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    ps.place_po(db, po_id, actor, client)
    db.commit()
    return _po(db, po_id)


@router.post("/purchase-orders/{po_id}/cancel")
def cancel_po(po_id: int, data: ReasonIn = Body(default_factory=ReasonIn), actor: User = Depends(guard),
              db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    ps.cancel_po(db, po_id, actor, client, data.reason)
    db.commit()
    return _po(db, po_id)


@router.post("/purchase-orders/{po_id}/close")
def close_po(po_id: int, data: ReasonIn = Body(default_factory=ReasonIn), actor: User = Depends(guard),
             db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    ps.close_po(db, po_id, actor, client, data.reason)
    db.commit()
    return _po(db, po_id)


# ------------------------------------------------------------------ receipts, returns, payments
@router.post("/purchase-orders/{po_id}/receipts", status_code=status.HTTP_201_CREATED)
def create_receipt(po_id: int, data: ReceiptIn, actor: User = Depends(guard), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    """Saves a draft goods receipt. Stock changes only when it is confirmed."""
    ps.create_receipt(db, po_id, data, actor, client)
    db.commit()
    return _po(db, po_id)


@router.post("/purchase-orders/{po_id}/receipts/{receipt_id}/confirm")
def confirm_receipt(po_id: int, receipt_id: int, data: ConfirmReceiptIn = Body(default_factory=ConfirmReceiptIn),
                    actor: User = Depends(guard), db: Session = Depends(get_db), client: ClientInfo = Depends(get_client_info)):
    ps.confirm_receipt(db, po_id, receipt_id, data.update_product_cost, actor, client)
    db.commit()
    return _po(db, po_id)


@router.delete("/purchase-orders/{po_id}/receipts/{receipt_id}")
def delete_receipt(po_id: int, receipt_id: int, actor: User = Depends(guard), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    ps.delete_receipt(db, po_id, receipt_id, actor, client)
    db.commit()
    return _po(db, po_id)


@router.post("/purchase-orders/{po_id}/returns", status_code=status.HTTP_201_CREATED)
def create_return(po_id: int, data: ReturnIn, actor: User = Depends(guard), db: Session = Depends(get_db),
                  client: ClientInfo = Depends(get_client_info)):
    ps.create_return(db, po_id, data, actor, client)
    db.commit()
    return _po(db, po_id)


@router.get("/supplier-payments")
def list_payments(params: PageParams = Depends(), supplier_id: int | None = None, q: str | None = Query(None, max_length=100),
                  date_from: date | None = None, date_to: date | None = None, _: User = Depends(guard), db: Session = Depends(get_db)):
    return ps.list_payments(db, params, supplier_id, date_from, date_to, q)


@router.post("/supplier-payments", status_code=status.HTTP_201_CREATED)
def record_payment(data: PaymentIn, actor: User = Depends(guard), db: Session = Depends(get_db),
                   client: ClientInfo = Depends(get_client_info)):
    p = ps.record_payment(db, data, actor, client)
    db.commit()
    return ps.payment_out(p, ps.get_supplier(db, p.supplier_id))
