import io
from pathlib import Path

import pytest
from PIL import Image

from app.core.config import settings
from tests.conftest import auth, make_category, make_product

URL = "/api/v1/admin/products"


def png(w=640, h=480, color=(30, 120, 70), fmt="PNG", exif_gps=False) -> bytes:
    img = Image.new("RGB", (w, h), color)
    buf = io.BytesIO()
    if exif_gps:
        exif = Image.Exif()
        exif[0x010F] = "SpyCam"           # Make
        exif[0x8825] = {2: (12.0, 58.0, 0.0)}  # GPSInfo latitude
        img.save(buf, "JPEG", exif=exif)
    else:
        img.save(buf, fmt)
    return buf.getvalue()


def disk(url: str) -> Path:
    return Path(settings.UPLOAD_DIR) / url.removeprefix("/uploads/")


@pytest.fixture
def product(client, superadmin_token):
    cat = make_category(client, superadmin_token, "Dairy")
    return make_product(client, superadmin_token, cat["id"])


def _upload(client, token, pid, *blobs):
    files = [("files", (f"img{i}.png", io.BytesIO(b), "image/png")) for i, b in enumerate(blobs)]
    return client.post(f"{URL}/{pid}/images", headers=auth(token), files=files)


def test_upload_multiple_converts_to_webp_with_thumbnails(client, superadmin_token, product):
    r = _upload(client, superadmin_token, product["id"], png(2400, 1200), png(300, 300, fmt="JPEG"))
    assert r.status_code == 201, r.text
    imgs = r.json()["images"]
    assert len(imgs) == 2 and imgs[0]["is_primary"] and not imgs[1]["is_primary"]
    first = imgs[0]
    assert first["url"].endswith(".webp") and first["thumb_url"].endswith("_thumb.webp")
    assert (first["width"], first["height"]) == (1600, 800)   # capped at 1600 on the long side
    with Image.open(disk(first["url"])) as im:
        assert im.format == "WEBP" and im.size == (1600, 800)
    with Image.open(disk(first["thumb_url"])) as th:
        assert max(th.size) == 400
    assert client.get(first["url"]).status_code == 200
    assert first["alt_text"] == product["name"]


def test_exif_and_gps_metadata_is_stripped(client, superadmin_token, product):
    r = client.post(f"{URL}/{product['id']}/images", headers=auth(superadmin_token),
                    files=[("files", ("photo.jpg", io.BytesIO(png(800, 600, exif_gps=True)), "image/jpeg"))])
    url = r.json()["images"][0]["url"]
    with Image.open(disk(url)) as im:
        assert not im.getexif()
        assert b"SpyCam" not in disk(url).read_bytes()


def test_primary_reorder_alt_and_delete(client, superadmin_token, product):
    imgs = _upload(client, superadmin_token, product["id"], png(), png(color=(200, 0, 0)), png(color=(0, 0, 200))).json()["images"]
    ids = [i["id"] for i in imgs]
    d = client.patch(f"{URL}/{product['id']}/images/{ids[2]}", headers=auth(superadmin_token),
                     json={"is_primary": True, "alt_text": "Back of pack"}).json()
    assert [i["id"] for i in d["images"] if i["is_primary"]] == [ids[2]]
    d = client.put(f"{URL}/{product['id']}/images/order", headers=auth(superadmin_token), json={"image_ids": [ids[2], ids[0], ids[1]]}).json()
    assert [i["id"] for i in d["images"]] == [ids[2], ids[0], ids[1]]
    assert client.put(f"{URL}/{product['id']}/images/order", headers=auth(superadmin_token), json={"image_ids": [ids[0]]}).status_code == 422

    target = next(i for i in d["images"] if i["id"] == ids[2])
    d = client.delete(f"{URL}/{product['id']}/images/{ids[2]}", headers=auth(superadmin_token)).json()
    assert len(d["images"]) == 2 and sum(i["is_primary"] for i in d["images"]) == 1   # next image promoted
    assert not disk(target["url"]).exists() and not disk(target["thumb_url"]).exists()


def test_image_attached_to_variant(client, superadmin_token, product):
    img = _upload(client, superadmin_token, product["id"], png()).json()["images"][0]
    vid = product["variants"][0]["id"]
    d = client.patch(f"{URL}/{product['id']}/images/{img['id']}", headers=auth(superadmin_token), json={"variant_id": vid}).json()
    assert d["images"][0]["variant_id"] == vid
    assert client.patch(f"{URL}/{product['id']}/images/{img['id']}", headers=auth(superadmin_token), json={"variant_id": 999999}).status_code == 404


@pytest.mark.parametrize("blob,code", [
    (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", 415),
    (b"GIF89a" + b"\x00" * 100, 415),
    (b"\x89PNG\r\n\x1a\n" + b"garbage" * 20, 415),   # PNG signature, broken body
    (png(50, 50), 422),                               # too small
    (png(fmt="TIFF"), 415),                           # a real TIFF: its decoder is never even run
    (png(fmt="BMP"), 415),
    (png(fmt="GIF"), 415),
], ids=["svg-with-script", "gif-header-only", "png-broken-body", "png-too-small", "real-tiff", "real-bmp", "real-gif"])
def test_rejects_bad_images_and_keeps_nothing(client, superadmin_token, product, blob, code):
    before = set(Path(settings.UPLOAD_DIR).rglob("*"))
    r = _upload(client, superadmin_token, product["id"], png(), blob)   # first file is fine, second bad
    assert r.status_code == code
    assert set(Path(settings.UPLOAD_DIR).rglob("*")) - before <= {p for p in Path(settings.UPLOAD_DIR).rglob("*") if p.is_dir()}
    assert client.get(f"{URL}/{product['id']}", headers=auth(superadmin_token)).json()["images"] == []


def test_image_count_limit(client, superadmin_token, product):
    client.put("/api/v1/admin/settings/catalog", headers=auth(superadmin_token), json={"max_images_per_product": 2})
    assert _upload(client, superadmin_token, product["id"], png(), png()).status_code == 201
    r = _upload(client, superadmin_token, product["id"], png())
    assert r.status_code == 422 and r.json()["code"] == "too_many_images"


def test_image_endpoints_need_products_permission(client, customer_token, product):
    assert _upload(client, customer_token, product["id"], png()).status_code == 403


def test_brand_logo_upload(client, superadmin_token):
    b = client.post("/api/v1/admin/brands", headers=auth(superadmin_token), json={"name": "Amul"}).json()
    r = client.post(f"/api/v1/admin/brands/{b['id']}/logo", headers=auth(superadmin_token),
                    files={"file": ("l.png", io.BytesIO(png(500, 500)), "image/png")})
    assert r.status_code == 200 and r.json()["logo_url"].endswith(".webp")
    assert disk(r.json()["logo_url"]).exists()


def test_only_png_jpeg_webp_decoders_ever_touch_uploads(monkeypatch):
    """Phase 12: uploaded bytes are opened with formats=PNG/JPEG/WEBP, so other plugins' parsers can't be reached."""
    from PIL import TiffImagePlugin

    from app.core.exceptions import AppError
    from app.services import image_service

    def explode(*a, **k):
        raise AssertionError("the TIFF parser was run on an upload")

    monkeypatch.setattr(TiffImagePlugin.TiffImageFile, "_open", explode)
    with pytest.raises(AppError) as e:
        image_service._open(png(fmt="TIFF"))
    assert e.value.status_code == 415
