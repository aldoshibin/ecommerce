"""Background worker for deployment: one process that runs every scheduled job.

    python -m app.jobs.worker            # forever (docker-compose "worker" service)
    python -m app.jobs.worker --once     # one pass of every job, then exit (used by tests and smoke checks)

Jobs:
  * notifications  — sends queued emails / SMS, retries failures          every NOTIFY_EVERY seconds (30)
  * expire_orders  — cancels online orders left unpaid past the window     every EXPIRE_EVERY seconds (300)

A failing job is logged and retried on its next turn; it never stops the other job or the worker.
SIGTERM (docker stop) finishes the current job and exits cleanly.
"""
import logging
import os
import signal
import sys
import time

from app.jobs import expire_orders, notifications

log = logging.getLogger("worker")

JOBS = [
    ("notifications", notifications.run_once, int(os.getenv("NOTIFY_EVERY", "30"))),
    ("expire_orders", expire_orders.main, int(os.getenv("EXPIRE_EVERY", "300"))),
]

_stop = False


def _request_stop(*_):
    global _stop
    _stop = True


def run_pass(now: float, due: dict) -> None:
    for name, fn, every in JOBS:
        if now < due.get(name, 0):
            continue
        try:
            log.info("%s: %s", name, fn())
        except Exception:  # noqa: BLE001 — one bad run must not kill the worker
            log.exception("%s failed; retrying in %ss", name, every)
        due[name] = now + every


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    due: dict = {}
    if "--once" in sys.argv:
        run_pass(time.monotonic(), due)
        return
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)
    log.info("worker started: %s", ", ".join(f"{n} every {e}s" for n, _, e in JOBS))
    while not _stop:
        run_pass(time.monotonic(), due)
        for _ in range(5):          # sleep in short steps so SIGTERM is honoured within a second
            if _stop:
                break
            time.sleep(0.2)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
