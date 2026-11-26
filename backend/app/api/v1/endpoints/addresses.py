from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_customer
from app.models.user import User
from app.schemas.address import AddressCreate, AddressOut, AddressUpdate
from app.services import address_service

router = APIRouter(prefix="/account/addresses", tags=["Customer · Addresses"])


@router.get("", response_model=list[AddressOut])
def list_addresses(user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return address_service.list_addresses(db, user)


@router.post("", response_model=AddressOut, status_code=status.HTTP_201_CREATED)
def create_address(data: AddressCreate, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    addr = address_service.create_address(db, user, data)
    db.commit()
    return addr


@router.get("/{address_id}", response_model=AddressOut)
def get_address(address_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    return address_service.get_address(db, user, address_id)


@router.patch("/{address_id}", response_model=AddressOut)
def update_address(
    address_id: int, data: AddressUpdate, user: User = Depends(require_customer), db: Session = Depends(get_db)
):
    addr = address_service.update_address(db, user, address_id, data)
    db.commit()
    db.refresh(addr)
    return addr


@router.post("/{address_id}/default", response_model=AddressOut)
def set_default(address_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    addr = address_service.update_address(db, user, address_id, AddressUpdate(is_default=True))
    db.commit()
    db.refresh(addr)
    return addr


@router.delete("/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_address(address_id: int, user: User = Depends(require_customer), db: Session = Depends(get_db)):
    address_service.delete_address(db, user, address_id)
    db.commit()
