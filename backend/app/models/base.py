from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Numeric, func
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Unsigned BIGINT on MySQL, plain BIGINT elsewhere.
BigIntPK = BigInteger().with_variant(mysql.BIGINT(unsigned=True), "mysql")

# Money is always DECIMAL(14,2) and mapped to python Decimal — never float.
Money = Numeric(14, 2, asdecimal=True)
Rate = Numeric(5, 2, asdecimal=True)


def utcnow() -> datetime:
    """Naive UTC, truncated to whole seconds. MySQL DATETIME stores whole seconds and *rounds* the
    fraction, so an un-truncated value could be saved up to 0.5 s in the future (e.g. a membership
    activated "now" would briefly look like it starts later)."""
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


class Base(DeclarativeBase):
    type_annotation_map = {Decimal: Money}


class IdMixin:
    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), default=utcnow, onupdate=utcnow
    )


class SoftDeleteMixin:
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
