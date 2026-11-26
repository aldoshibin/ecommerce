"""Gap-free document numbers per financial year, e.g. PO/2026-27/00001.

The sequence row is locked (SELECT … FOR UPDATE) for the rest of the transaction, so two concurrent
requests can never get the same number, and a rolled-back transaction gives its number back.
"""

from datetime import date

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.purchasing import DocumentSequence


def financial_year(d: date) -> str:
    """Indian financial year (April–March): 19 Nov 2026 → "2026-27", 10 Feb 2027 → "2026-27"."""
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def _lock(db: Session, doc_type: str, fy: str) -> DocumentSequence:
    where = (DocumentSequence.doc_type == doc_type, DocumentSequence.financial_year == fy)
    # Plain (non-locking) existence check first. Locking a row that doesn't exist yet takes a gap lock,
    # and two requests doing that and then inserting deadlock each other.
    if db.execute(select(DocumentSequence.id).where(*where)).first() is None:
        # Create the row in its own short transaction; INSERT IGNORE makes concurrent creators harmless.
        with db.get_bind().connect() as conn:
            conn.execute(text("INSERT IGNORE INTO document_sequences (doc_type, financial_year, last_number, created_at, updated_at) "
                              "VALUES (:t, :fy, 0, NOW(), NOW())"), {"t": doc_type, "fy": fy})
            conn.commit()
    return db.execute(select(DocumentSequence).where(*where).with_for_update().execution_options(populate_existing=True)).scalar_one()


def next_number(db: Session, doc_type: str, on: date, width: int = 5) -> str:
    fy = financial_year(on)
    seq = _lock(db, doc_type, fy)
    seq.last_number += 1
    db.flush()
    return f"{doc_type}/{fy}/{seq.last_number:0{width}d}"


def next_code(db: Session, prefix: str, width: int = 4) -> str:
    """Non-yearly codes, e.g. SUP-0001."""
    seq = _lock(db, prefix, "all")
    seq.last_number += 1
    db.flush()
    return f"{prefix}-{seq.last_number:0{width}d}"
