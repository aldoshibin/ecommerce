"""Cancel online orders that weren't paid within the payment window (stock and voucher go back).

Run every few minutes from cron / a systemd timer:  python -m app.jobs.expire_orders
The same check also runs whenever orders are listed or placed, so this job only keeps stock free sooner.
"""
from app.core.database import SessionLocal
from app.services.order_service import expire_due


def main() -> int:
    with SessionLocal() as db:
        n = expire_due(db)
    print(f"Expired {n} unpaid order(s)")
    return n


if __name__ == "__main__":
    main()
