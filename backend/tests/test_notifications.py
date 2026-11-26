"""Phase 10: in-app / email / SMS notifications, templates, delivery queue, campaigns and membership reminders."""
import json
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, text

from app.core.config import settings
from app.models.base import utcnow
from app.models.membership import CustomerMembership
from app.models.notification import Notification, NotificationOutbox
from app.notifications import providers
from app.notifications.providers import DeliveryError, MemoryProvider, Msg91Provider, TwilioProvider
from app.services import notification_service as ns
from tests.conftest import auth, register, set_setting
from tests.test_fulfilment import deliver, partner, ship, to_packed
from tests.test_memberships import buy, make_plan, pay
from tests.test_orders import API, add, cust, fake_gateway, fresh, pay_online, place, shop, staff  # noqa: F401

ADM = f"{API}/admin/notifications"


@pytest.fixture(autouse=True)
def mail():
    box = {"email": MemoryProvider(), "sms": MemoryProvider()}
    providers.set_provider("email", box["email"])
    providers.set_provider("sms", box["sms"])
    yield box
    providers.set_provider("email", None)
    providers.set_provider("sms", None)


def inbox(db, email):
    fresh(db)
    uid = db.execute(text("SELECT id FROM users WHERE email=:e"), {"e": email}).scalar()
    return list(db.execute(select(Notification).where(Notification.user_id == uid).order_by(Notification.id)).scalars())


def outbox(db, **where):
    fresh(db)
    stmt = select(NotificationOutbox).order_by(NotificationOutbox.id)
    for k, v in where.items():
        stmt = stmt.where(getattr(NotificationOutbox, k) == v)
    return list(db.execute(stmt).scalars())


def events(rows):
    return [r.event for r in rows]


# ================================================================== registration, rendering, delivery
def test_welcome_on_registration_and_marketing_opt_in(client, db, mail):
    r = client.post(f"{API}/auth/register", json={"full_name": "Asha <b>Rao</b>", "email": "asha@example.com", "phone": "9876543210",
                                                  "password": "Passw0rd!", "marketing_opt_in": True})
    assert r.status_code == 201, r.text
    tok = r.json()["access_token"]
    n = inbox(db, "asha@example.com")
    assert events(n) == ["welcome"] and n[0].title.startswith("Welcome to") and n[0].link == "/shop"
    q = outbox(db)
    assert [(o.channel, o.event, o.status) for o in q] == [("email", "welcome", "queued")]       # SMS is off by default
    assert "<b>" not in q[0].html and "&lt;b&gt;" not in q[0].html                              # first name only, and escaped
    assert "http://localhost:3000/shop" in q[0].body
    prefs = client.get(f"{API}/account/preferences", headers=auth(tok)).json()
    assert prefs["marketing_email"] is True and prefs["marketing_sms"] is True
    assert ns.dispatch(db) == {"sent": 1, "retry": 0, "failed": 0, "skipped": 0, "busy": 0}
    assert mail["email"].sent[0].to == "asha@example.com" and mail["email"].sent[0].subject.startswith("Welcome to")
    assert outbox(db)[0].status == "sent" and outbox(db)[0].provider == "memory"
    assert ns.dispatch(db)["sent"] == 0                                                         # nothing sent twice
    plain = register(client, "ravi@example.com", "9876500000")["access_token"]
    assert client.get(f"{API}/account/preferences", headers=auth(plain)).json()["marketing_email"] is False


def test_html_is_escaped():
    assert ns.render("Hi {name}, {x}", {"name": "<script>"}, html=True) == "Hi &lt;script&gt;, {x}"
    assert ns.render("Hi {name}", {"name": "<script>"}) == "Hi <script>"


def test_retries_backoff_permanent_failures_and_switches(client, db, mail, superadmin_token):
    register(client)
    mail["email"].fail_with = DeliveryError("Connection refused")
    assert ns.dispatch(db)["retry"] == 1
    o = outbox(db)[0]
    assert o.status == "queued" and o.attempts == 1 and o.last_error == "Connection refused" and o.next_attempt_at > utcnow()
    assert ns.dispatch(db)["sent"] == 0                                                         # not due yet
    for _ in range(settings.NOTIFY_MAX_ATTEMPTS - 1):
        db.execute(text("UPDATE notification_outbox SET next_attempt_at = :t"), {"t": utcnow() - timedelta(seconds=1)})
        db.commit()
        ns.dispatch(db)
    o = outbox(db)[0]
    assert o.status == "failed" and o.attempts == settings.NOTIFY_MAX_ATTEMPTS
    mail["email"].fail_with = None
    r = client.post(f"{ADM}/outbox/{o.id}/retry", headers=auth(superadmin_token))
    assert r.status_code == 200 and r.json()["status"] == "sent"
    assert client.post(f"{ADM}/outbox/{o.id}/retry", headers=auth(superadmin_token)).status_code == 409
    # permanent errors aren't retried
    register(client, "ravi@example.com", "9876500000")
    mail["email"].fail_with = DeliveryError("Address refused", permanent=True)
    res = ns.dispatch(db)
    assert res["failed"] == 1, res
    # emails switched off after queueing → skipped, not sent
    mail["email"].fail_with = None
    register(client, "meena@example.com", "9876500001")
    set_setting(db, "notifications", "email_enabled", "false")
    assert ns.dispatch(db)["skipped"] == 1
    register(client, "kiran@example.com", "9876500002")
    assert [o.event for o in outbox(db, recipient="kiran@example.com")] == []                  # off: nothing queued
    log = client.get(f"{ADM}/outbox", headers=auth(superadmin_token), params={"status": "skipped"}).json()
    assert log["total"] == 1 and log["summary"]["failed"] == 1 and "switched off" in log["items"][0]["last_error"]


# ================================================================== order lifecycle
def test_order_lifecycle_notifications(client, shop, cust, superadmin_token, db, mail):
    p = partner(client, superadmin_token)
    add(client, cust["token"], shop["ghee"], "2")
    o = place(client, cust, "cod")
    deliver(client, superadmin_token, o["id"], p["id"])
    n = inbox(db, "asha@example.com")
    assert events(n) == ["welcome", "order_confirmed", "order_shipped", "order_delivered"]
    assert n[1].title == f"Order {o['order_number']} confirmed" and "₹500.00" in n[1].body and n[1].link == f"/account/orders/{o['id']}"
    assert "BD10001" in n[2].body
    mails = outbox(db, channel="email")
    assert events(mails) == ["welcome", "order_confirmed", "order_shipped", "order_delivered"]
    assert "https://track.example.com/awb/BD10001" in mails[2].body and "Cash on delivery" in mails[1].body
    # online: confirmation + payment receipt on verified payment (not on placing)
    add(client, cust["token"], shop["ghee"], "1")
    o2 = place(client, cust, "online")
    assert events(inbox(db, "asha@example.com"))[-1] == "order_delivered"
    pay_online(client, cust, o2)
    assert events(inbox(db, "asha@example.com"))[-2:] == ["order_confirmed", "payment_received"]
    assert "UPI" in outbox(db, event="payment_received")[0].body
    # cancellation with refund
    staff(client, superadmin_token, f"/{o2['id']}/cancel", {"reason": "Item damaged in store"})
    assert events(inbox(db, "asha@example.com"))[-2:] == ["refund_processed", "order_cancelled"]
    assert "Item damaged in store" in inbox(db, "asha@example.com")[-1].body
    assert "₹290.00" in outbox(db, event="refund_processed")[0].subject


def test_rolled_back_orders_send_nothing(client, shop, cust, db):
    add(client, cust["token"], shop["ghee"], "1")
    place(client, cust, "cod", total="1.00", expect=409)                                        # price_changed → rollback
    assert events(inbox(db, "asha@example.com")) == ["welcome"] and events(outbox(db)) == ["welcome"]


# ================================================================== SMS
def test_sms_queue_and_providers(client, shop, cust, superadmin_token, db, mail):
    set_setting(db, "notifications", "sms_enabled", "true")
    add(client, cust["token"], shop["ghee"], "1")
    place(client, cust, "cod")
    sms = outbox(db, channel="sms")
    assert [(s.event, s.recipient) for s in sms] == [("order_confirmed", "9876543210")]
    assert "order ORD/" in sms[0].body and "confirmed" in sms[0].body
    ns.dispatch(db)
    assert mail["sms"].sent[0].to == "9876543210"

    seen = []

    def twilio(req: httpx.Request):
        seen.append(req)
        return httpx.Response(201, json={"sid": "SM123"})
    tw = TwilioProvider(transport=httpx.MockTransport(twilio))
    ref = tw.send(providers.Message(channel="sms", to="98765 43210", body="Hello"))
    form = dict(x.split("=") for x in seen[0].content.decode().split("&"))
    assert ref == "SM123" and form["To"] == "%2B919876543210" and seen[0].headers["authorization"].startswith("Basic ")
    bad = TwilioProvider(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"message": "invalid"})))
    with pytest.raises(DeliveryError) as e:
        bad.send(providers.Message(channel="sms", to="9876543210", body="x"))
    assert e.value.permanent

    with pytest.raises(DeliveryError) as e:
        Msg91Provider().send(providers.Message(channel="sms", to="9876543210", body="x"))
    assert e.value.permanent and "template id" in str(e.value)
    got = []
    m91 = Msg91Provider(transport=httpx.MockTransport(lambda r: got.append(json.loads(r.content)) or httpx.Response(
        200, json={"type": "success", "message": "req-1"})))
    assert m91.send(providers.Message(channel="sms", to="9876543210", body="x", template_id="DLT1", variables={"name": "Asha"})) == "req-1"
    assert got[0] == {"template_id": "DLT1", "short_url": "0", "recipients": [{"mobiles": "919876543210", "name": "Asha"}]}
    down = Msg91Provider(transport=httpx.MockTransport(lambda r: httpx.Response(503, text="busy")))
    with pytest.raises(DeliveryError) as e:
        down.send(providers.Message(channel="sms", to="9876543210", body="x", template_id="DLT1"))
    assert not e.value.permanent


# ================================================================== templates
def test_templates_edit_switch_off_and_test_send(client, shop, cust, superadmin_token, admin_token, db, mail):
    h = auth(superadmin_token)
    ts = client.get(f"{ADM}/templates", headers=h).json()
    assert len(ts) == 30 and {t["channel"] for t in ts} == {"in_app", "email", "sms"}
    email_tpl = next(t for t in ts if t["event"] == "order_confirmed" and t["channel"] == "email")
    assert "order_number" in email_tpl["placeholders"]
    r = client.put(f"{ADM}/templates/{email_tpl['id']}", headers=h, json={"subject": "Order {order_no}", "body": "Hi {nme}", "is_active": True})
    assert r.status_code == 422
    errs = {e["field"]: e["message"] for e in r.json()["errors"]}
    assert errs == {"subject": "Unknown placeholder: {order_no}", "body": "Unknown placeholder: {nme}"}
    r = client.put(f"{ADM}/templates/{email_tpl['id']}", headers=h,
                   json={"subject": "Thanks, {name}! Order {order_number}", "body": "Total {total}.", "is_active": True})
    assert r.status_code == 200
    inapp = next(t for t in ts if t["event"] == "order_confirmed" and t["channel"] == "in_app")
    client.put(f"{ADM}/templates/{inapp['id']}", headers=h, json={"subject": inapp["subject"], "body": inapp["body"], "is_active": False})
    add(client, cust["token"], shop["ghee"], "1")
    o = place(client, cust, "cod")
    assert events(inbox(db, "asha@example.com")) == ["welcome"]                                  # in-app switched off
    m = outbox(db, event="order_confirmed")[0]
    assert m.subject == f"Thanks, Asha! Order {o['order_number']}" and m.body == "Total ₹290.00."
    # test send goes to the staff member, filled with sample values
    r = client.post(f"{ADM}/templates/{email_tpl['id']}/test", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "sent"
    assert mail["email"].sent[-1].subject == "[Test] Thanks, Super! Order ORD/2026-27/00123"
    assert client.post(f"{ADM}/templates/{inapp['id']}/test", headers=h).status_code == 409
    assert client.get(f"{ADM}/templates", headers=auth(cust["token"])).status_code == 403
    assert client.get(f"{ADM}/templates", headers=auth(admin_token)).status_code == 200            # Admins get notifications.manage


# ================================================================== customer inbox
def test_customer_inbox_read_state(client, shop, cust, db):
    add(client, cust["token"], shop["ghee"], "1")
    place(client, cust, "cod")
    h = auth(cust["token"])
    page = client.get(f"{API}/account/notifications", headers=h).json()
    assert page["unread"] == 2 and [n["event"] for n in page["items"]] == ["order_confirmed", "welcome"]
    other = register(client, "ravi@example.com", "9876500000")["access_token"]
    assert client.post(f"{API}/account/notifications/{page['items'][0]['id']}/read", headers=auth(other)).json() == {"unread": 1}
    assert client.get(f"{API}/account/notifications/unread-count", headers=h).json() == {"unread": 2}   # not someone else's
    assert client.post(f"{API}/account/notifications/{page['items'][0]['id']}/read", headers=h).json() == {"unread": 1}
    assert client.get(f"{API}/account/notifications", headers=h, params={"unread": True}).json()["total"] == 1
    assert client.post(f"{API}/account/notifications/read-all", headers=h).json() == {"unread": 0}
    r = client.put(f"{API}/account/preferences", headers=h, json={"marketing_email": True, "marketing_sms": False})
    assert r.json()["marketing_email"] is True


# ================================================================== campaigns
def test_campaigns_audience_and_consent(client, superadmin_token, db, mail):
    h = auth(superadmin_token)
    plan = make_plan(client, superadmin_token, fee="0")
    a = client.post(f"{API}/auth/register", json={"full_name": "Asha Rao", "email": "asha@example.com", "phone": "9876543210",
                                                  "password": "Passw0rd!", "marketing_opt_in": True}).json()["access_token"]
    buy(client, a, plan["id"])                                                                   # free plan: active at once
    register(client, "ravi@example.com", "9876500000")                                          # no consent
    set_setting(db, "notifications", "sms_enabled", "true")
    pv = client.get(f"{ADM}/campaigns/audience", headers=h, params={"audience": "members"}).json()
    assert (pv["customers"], pv["email_opt_in"], pv["sms_opt_in"]) == (1, 1, 1)
    assert client.get(f"{ADM}/campaigns/audience", headers=h, params={"audience": "all"}).json()["customers"] == 2
    assert client.get(f"{ADM}/campaigns/audience", headers=h, params={"audience": "plan"}).status_code == 422
    body = {"title": "Diwali sale: 20% off sweets", "body": "Members save more this week.", "link": "/shop", "audience": "all",
            "channels": ["in_app", "email", "sms"]}
    assert client.post(f"{ADM}/campaigns", headers=h, json={**body, "link": "javascript:alert(1)"}).status_code == 422
    c = client.post(f"{ADM}/campaigns", headers=h, json=body).json()
    assert c["counts"] == {"in_app": 2, "email": 1, "sms": 1}                                     # email/SMS only with consent
    promo = outbox(db, event="promotion", channel="email")[0]
    assert promo.recipient == "asha@example.com" and "Stop offer emails" in promo.html and "/account/notifications" in promo.body
    assert "STOP" in outbox(db, event="promotion", channel="sms")[0].body
    assert events(inbox(db, "ravi@example.com"))[-1] == "promotion"
    c2 = client.post(f"{ADM}/campaigns", headers=h, json={**body, "audience": "non_members", "channels": ["in_app"]}).json()
    assert c2["counts"] == {"in_app": 1, "email": 0, "sms": 0}
    lst = client.get(f"{ADM}/campaigns", headers=h).json()
    assert [x["id"] for x in lst["items"]] == [c2["id"], c["id"]]


# ================================================================== membership reminders
    for i, phone in ((1, "9876511111"), (2, None)):                                            # counts above 1 (not just "any")
        client.post(f"{API}/auth/register", json={"full_name": f"Opt In {i}", "email": f"optin{i}@example.com", "phone": phone,
                                                  "password": "Passw0rd!", "marketing_opt_in": True})
    pv = client.get(f"{ADM}/campaigns/audience", headers=h, params={"audience": "all"}).json()
    assert (pv["customers"], pv["email_opt_in"], pv["sms_opt_in"]) == (4, 3, 2)


def test_membership_activation_expiry_reminders(client, superadmin_token, db, mail):
    plan = make_plan(client, superadmin_token, fee="499")
    tok = register(client)["access_token"]
    m = buy(client, tok, plan["id"])
    pay(client, superadmin_token, m["id"], "499.00")
    n = inbox(db, "asha@example.com")
    assert events(n) == ["welcome", "membership_activated"] and "Gold" in n[1].title
    # ends in 3 days → one reminder
    db.execute(text("UPDATE customer_memberships SET ends_at = :e WHERE id = :i"), {"e": utcnow() + timedelta(days=3, hours=1), "i": m["id"]})
    db.commit()
    assert ns.membership_reminders(db) == {"expiring": 1, "expired": 0}
    assert ns.membership_reminders(db) == {"expiring": 0, "expired": 0}
    msg = inbox(db, "asha@example.com")[-1]
    assert msg.event == "membership_expiring" and "3 days" in msg.title
    # ended → one "expired"
    db.execute(text("UPDATE customer_memberships SET ends_at = :e WHERE id = :i"), {"e": utcnow() - timedelta(minutes=5), "i": m["id"]})
    db.commit()
    assert ns.membership_reminders(db) == {"expiring": 0, "expired": 1}
    assert ns.membership_reminders(db)["expired"] == 0
    fresh(db)
    assert db.get(CustomerMembership, m["id"]).status == "expired"
    # reminders off
    set_setting(db, "notifications", "expiry_reminder_days", "0")
    tok2 = register(client, "ravi@example.com", "9876500000")["access_token"]
    m2 = buy(client, tok2, plan["id"])
    pay(client, superadmin_token, m2["id"], "499.00")
    db.execute(text("UPDATE customer_memberships SET ends_at = :e WHERE id = :i"), {"e": utcnow() + timedelta(days=2), "i": m2["id"]})
    db.commit()
    assert ns.membership_reminders(db)["expiring"] == 0
    from app.jobs.notifications import run_once
    out = run_once()
    assert set(out) == {"reminders", "delivery"} and out["delivery"]["sent"] >= 1
