"""Membership expiry reminders + delivery of queued emails and SMS.

Run every minute (cron / systemd timer):   python -m app.jobs.notifications
Add --loop to keep running and poll every 30 seconds (e.g. as a small worker process).
"""
import sys
import time

from app.core.database import SessionLocal
from app.services.notification_service import dispatch, membership_reminders


def run_once() -> dict:
    with SessionLocal() as db:
        reminders = membership_reminders(db)
        sent = dispatch(db)
    return {"reminders": reminders, "delivery": sent}


def main() -> None:
    if "--loop" in sys.argv:
        while True:
            print(run_once(), flush=True)
            time.sleep(30)
    else:
        print(run_once())


if __name__ == "__main__":
    main()
