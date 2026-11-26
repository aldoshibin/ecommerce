"""The deployment worker: both jobs run on schedule, a failing job can't kill the worker, SIGTERM stops it."""
import os
import signal
import subprocess
import sys
import time

from app.jobs import worker


def test_each_job_runs_on_its_own_schedule_and_failures_are_isolated(monkeypatch):
    calls = []

    def boom():
        calls.append("notifications")
        raise RuntimeError("smtp down")

    monkeypatch.setattr(worker, "JOBS", [("notifications", boom, 30), ("expire_orders", lambda: calls.append("expire") or 0, 300)])
    due = {}
    worker.run_pass(1000.0, due)                      # both due; the first raises, the second still runs
    assert calls == ["notifications", "expire"]
    worker.run_pass(1010.0, due)                      # nothing is due yet
    assert calls == ["notifications", "expire"]
    worker.run_pass(1031.0, due)                      # the failed job retries on its own schedule
    assert calls == ["notifications", "expire", "notifications"]
    worker.run_pass(1301.0, due)
    assert calls[-2:] == ["notifications", "expire"]


def test_once_runs_the_real_jobs_against_the_database():
    r = subprocess.run([sys.executable, "-m", "app.jobs.worker", "--once"], capture_output=True, text=True, timeout=120,
                       env={**os.environ}, cwd=os.path.dirname(os.path.dirname(__file__)))
    assert r.returncode == 0, r.stderr
    assert "notifications: {'reminders'" in r.stderr and "expire_orders:" in r.stderr and "failed; retrying" not in r.stderr


def test_sigterm_stops_the_loop_cleanly():
    p = subprocess.Popen([sys.executable, "-m", "app.jobs.worker"], stderr=subprocess.PIPE, text=True,
                         env={**os.environ}, cwd=os.path.dirname(os.path.dirname(__file__)))
    try:
        deadline = time.time() + 60
        seen = ""
        while "expire_orders:" not in seen and time.time() < deadline:   # wait for the first full pass
            seen += p.stderr.readline()
        assert "worker started" in seen
        p.send_signal(signal.SIGTERM)
        assert p.wait(timeout=10) == 0
        assert "worker stopped" in p.stderr.read()
    finally:
        p.kill()
