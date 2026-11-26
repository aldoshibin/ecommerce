from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, NotFound
from app.models.base import utcnow
from app.models.user import User, UserAddress
from app.schemas.address import AddressCreate, AddressUpdate

MAX_ADDRESSES = 20


def _active(user_id: int):
    return select(UserAddress).where(UserAddress.user_id == user_id, UserAddress.deleted_at.is_(None))


def list_addresses(db: Session, user: User) -> list[UserAddress]:
    return list(db.execute(_active(user.id).order_by(UserAddress.is_default.desc(), UserAddress.id)).scalars())


def get_address(db: Session, user: User, address_id: int) -> UserAddress:
    # Always scoped by owner: another customer's address id returns 404, never their data.
    addr = db.execute(_active(user.id).where(UserAddress.id == address_id)).scalar_one_or_none()
    if addr is None:
        raise NotFound("Address not found")
    return addr


def _clear_default(db: Session, user_id: int) -> None:
    db.execute(
        update(UserAddress)
        .where(UserAddress.user_id == user_id, UserAddress.is_default.is_(True))
        .values(is_default=False)
    )


def create_address(db: Session, user: User, data: AddressCreate) -> UserAddress:
    existing = list_addresses(db, user)
    if len(existing) >= MAX_ADDRESSES:
        raise AppError(f"You can save at most {MAX_ADDRESSES} addresses", "address_limit")
    make_default = data.is_default or not existing
    if make_default:
        _clear_default(db, user.id)
    addr = UserAddress(user_id=user.id, **data.model_dump(exclude={"is_default"}), is_default=make_default)
    db.add(addr)
    db.flush()
    return addr


def update_address(db: Session, user: User, address_id: int, data: AddressUpdate) -> UserAddress:
    addr = get_address(db, user, address_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.pop("is_default", None):
        _clear_default(db, user.id)
        addr.is_default = True
    for k, v in changes.items():
        if v is not None:
            setattr(addr, k, v)
    db.flush()
    return addr


def delete_address(db: Session, user: User, address_id: int) -> None:
    # Soft delete: old orders keep a snapshot, but we keep the row for audit.
    addr = get_address(db, user, address_id)
    was_default = addr.is_default
    addr.deleted_at = utcnow()
    addr.is_default = False
    db.flush()
    if was_default:
        nxt = db.execute(_active(user.id).order_by(UserAddress.id)).scalars().first()
        if nxt:
            nxt.is_default = True
