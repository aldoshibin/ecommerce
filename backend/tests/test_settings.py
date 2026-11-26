import io
from pathlib import Path

import pytest

from app.core.config import settings as app_settings
from app.services.settings_service import get_setting
from tests.conftest import auth, register

URL = "/api/v1/admin/settings"
VALID_GSTIN = "29AAGCB7383J1Z4"  # Karnataka, valid check digit
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _group(data, name):
    return next(g for g in data if g["group"] == name)


def _value(data, group, key):
    return next(s["value"] for s in _group(data, group)["settings"] if s["key"] == key)


def test_superadmin_reads_grouped_settings_with_metadata(client, superadmin_token):
    data = client.get(URL, headers=auth(superadmin_token)).json()
    groups = [g["group"] for g in data]
    assert groups[:2] == ["company", "tax"] and "membership_popup" in groups
    gst = next(s for s in _group(data, "company")["settings"] if s["key"] == "gstin")
    assert gst["type"] == "gstin" and gst["label"] == "GSTIN"
    mode = next(s for s in _group(data, "tax")["settings"] if s["key"] == "shipping_gst_mode")
    assert {c["value"] for c in mode["choices"]} == {"highest_rate", "fixed_rate", "none"}


def test_settings_require_settings_permission(client, admin_token, customer_token):
    for t in (admin_token, customer_token):
        assert client.get(URL, headers=auth(t)).status_code == 403
        assert client.put(f"{URL}/company", headers=auth(t), json={"name": "Hacked"}).status_code == 403


def test_update_company_normalises_and_audits(client, superadmin_token, db):
    r = client.put(f"{URL}/company", headers=auth(superadmin_token), json={
        "name": "  Fresh Mart Pvt Ltd ", "gstin": VALID_GSTIN.lower(), "pan": "aagcb7383j", "state_code": "29",
        "email": "Help@FreshMart.in", "pincode": "560001"})
    assert r.status_code == 200, r.text
    vals = {s["key"]: s["value"] for s in r.json()["settings"]}
    assert vals["name"] == "Fresh Mart Pvt Ltd" and vals["gstin"] == VALID_GSTIN and vals["pan"] == "AAGCB7383J"
    assert vals["email"] == "help@freshmart.in"
    db.expire_all()
    assert get_setting(db, "company", "gstin") == VALID_GSTIN

    logs = client.get("/api/v1/admin/audit-logs", headers=auth(superadmin_token), params={"action": "settings.updated"}).json()
    assert logs["total"] == 1 and logs["items"][0]["new_values"]["gstin"] == VALID_GSTIN


@pytest.mark.parametrize("body,field", [
    ({"gstin": "29AAGCB7383J1Z5"}, "gstin"),          # bad check digit
    ({"gstin": "ABCDEFGHIJKLMNO"}, "gstin"),          # bad format
    ({"gstin": "27AAPFU0939F1ZV"}, "gstin"),          # valid, but state 27 ≠ registered 29
    ({"state_code": "55"}, "state_code"),
    ({"pan": "1234"}, "pan"),
    ({"email": "nope"}, "email"),
    ({"pincode": "0123"}, "pincode"),
    ({"name": ""}, "name"),                           # required
    ({"name": "x" * 151}, "name"),
    ({"not_a_setting": 1}, "not_a_setting"),
])
def test_company_validation(client, superadmin_token, body, field):
    r = client.put(f"{URL}/company", headers=auth(superadmin_token), json=body)
    assert r.status_code == 422, r.text
    assert field in [e["field"] for e in r.json()["errors"]]


def test_gstin_and_state_change_together(client, superadmin_token):
    r = client.put(f"{URL}/company", headers=auth(superadmin_token), json={"gstin": "27AAPFU0939F1ZV", "state_code": "27"})
    assert r.status_code == 200


def test_pan_must_match_gstin(client, superadmin_token):
    r = client.put(f"{URL}/company", headers=auth(superadmin_token), json={"gstin": VALID_GSTIN, "pan": "ABCDE1234F"})
    assert r.status_code == 422 and [e["field"] for e in r.json()["errors"]] == ["pan"]


def test_invalid_group_update_changes_nothing(client, superadmin_token, db):
    r = client.put(f"{URL}/company", headers=auth(superadmin_token), json={"name": "Valid Name Ltd", "email": "bad"})
    assert r.status_code == 422
    db.expire_all()
    assert get_setting(db, "company", "name") == "My Store Pvt Ltd"  # all-or-nothing


@pytest.mark.parametrize("group,body,ok", [
    ("tax", {"enforce_mrp_ceiling": False}, True),
    ("tax", {"enforce_mrp_ceiling": "no"}, False),
    ("tax", {"shipping_gst_mode": "fixed_rate", "shipping_gst_rate": "12"}, True),
    ("tax", {"shipping_gst_rate": "40"}, False),
    ("tax", {"shipping_gst_rate": "abc"}, False),
    ("tax", {"shipping_gst_mode": "sometimes"}, False),
    ("membership_popup", {"expiry_reminder_days": 14, "frequency": "once_per_day"}, True),
    ("membership_popup", {"expiry_reminder_days": 365}, False),
    ("membership_popup", {"expiry_reminder_days": True}, False),
    ("pricing", {"non_stack_strategy": "reject_voucher"}, True),
    ("invoice", {"prefix": ""}, False),
])
def test_typed_validation(client, superadmin_token, group, body, ok):
    r = client.put(f"{URL}/{group}", headers=auth(superadmin_token), json=body)
    assert (r.status_code == 200) is ok, r.text


def test_decimal_stored_with_two_places(client, superadmin_token, db):
    client.put(f"{URL}/tax", headers=auth(superadmin_token), json={"shipping_gst_rate": "12.5"})
    db.expire_all()
    from decimal import Decimal

    assert get_setting(db, "tax", "shipping_gst_rate") == Decimal("12.50")


def test_unknown_group_404(client, superadmin_token):
    assert client.put(f"{URL}/nope", headers=auth(superadmin_token), json={}).status_code == 404


def test_registration_settings_take_effect(client, superadmin_token):
    client.put(f"{URL}/registration", headers=auth(superadmin_token), json={"require_phone": True})
    r = client.post("/api/v1/auth/register", json={"full_name": "No Phone", "email": "np@example.com", "password": "Secret123"})
    assert r.status_code == 422 and r.json()["code"] == "phone_required"
    register(client, email="hasphone@example.com", phone="9988776655")

    client.put(f"{URL}/registration", headers=auth(superadmin_token), json={"enabled": False})
    r = client.post("/api/v1/auth/register", json={"full_name": "Late", "email": "late@example.com", "phone": "9988776600", "password": "Secret123"})
    assert r.status_code == 403
    assert client.get("/api/v1/settings/public").json()["registration"]["enabled"] is False


def test_public_endpoint_only_exposes_public_keys(client, superadmin_token):
    client.put(f"{URL}/company", headers=auth(superadmin_token), json={"gstin": VALID_GSTIN, "trade_name": "Fresh Mart"})
    pub = client.get("/api/v1/settings/public").json()
    assert pub["company"]["trade_name"] == "Fresh Mart"
    assert "gstin" not in pub["company"] and "pan" not in pub["company"]
    assert "tax" not in pub and "pricing" not in pub and "invoice" not in pub


# ------------------------------------------------------------- logo upload
def _upload(client, token, content, name="logo.png", ctype="image/png"):
    return client.post(f"{URL}/company/logo", headers=auth(token), files={"file": (name, io.BytesIO(content), ctype)})


def test_logo_upload_replace_and_remove(client, superadmin_token):
    r = _upload(client, superadmin_token, PNG)
    assert r.status_code == 200
    first = r.json()["logo_url"]
    assert first.startswith("/uploads/branding/") and first.endswith(".png") and "logo" not in first
    assert client.get(first).status_code == 200  # served
    disk = Path(app_settings.UPLOAD_DIR) / first.removeprefix("/uploads/")
    assert disk.is_file()
    assert client.get("/api/v1/settings/public").json()["company"]["logo_url"] == first

    webp = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 32
    second = _upload(client, superadmin_token, webp, "x.webp", "image/webp").json()["logo_url"]
    assert second.endswith(".webp") and not disk.exists()  # old file cleaned up

    assert client.delete(f"{URL}/company/logo", headers=auth(superadmin_token)).json() == {"logo_url": ""}
    assert not (Path(app_settings.UPLOAD_DIR) / second.removeprefix("/uploads/")).exists()


@pytest.mark.parametrize("content,name,ctype", [
    (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", "logo.svg", "image/svg+xml"),
    (b"<?php echo 'x'; ?>", "logo.png", "image/png"),             # lies about type
    (b"GIF89a" + b"\x00" * 20, "logo.gif", "image/gif"),
    (b"MZ\x90\x00", "logo.jpg", "image/jpeg"),
])
def test_logo_rejects_non_images(client, superadmin_token, content, name, ctype):
    r = _upload(client, superadmin_token, content, name, ctype)
    assert r.status_code == 415 and r.json()["code"] == "invalid_file_type"


def test_logo_size_limit(client, superadmin_token):
    big = PNG + b"\x00" * (app_settings.MAX_IMAGE_UPLOAD_MB * 1024 * 1024)
    r = _upload(client, superadmin_token, big)
    assert r.status_code == 413
    assert list((Path(app_settings.UPLOAD_DIR) / "branding").glob("*")) == [] or all(
        p.stat().st_size <= app_settings.MAX_IMAGE_UPLOAD_MB * 1024 * 1024 for p in (Path(app_settings.UPLOAD_DIR) / "branding").glob("*"))


def test_logo_upload_requires_permission(client, admin_token):
    assert _upload(client, admin_token, PNG).status_code == 403


def test_logo_key_cannot_be_set_directly(client, superadmin_token, db):
    client.put(f"{URL}/company", headers=auth(superadmin_token), json={"logo_url": "https://evil.example/x.png"})
    db.expire_all()
    assert get_setting(db, "company", "logo_url") == ""
