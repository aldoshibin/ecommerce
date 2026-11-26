"""Image processing for catalogue uploads.

Every upload is decoded and re-encoded with Pillow: that rejects anything that isn't really an
image, strips EXIF (including GPS) metadata, normalises orientation, caps the size, and produces
WebP files plus a thumbnail. The originals are never stored or served.
"""

import io
import secrets
from dataclasses import dataclass

from fastapi import UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings
from app.core.exceptions import AppError
from app.services.storage_service import storage

ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
MAX_PIXELS = 40_000_000  # decompression-bomb guard (≈ 7000 × 5700)
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


@dataclass
class StoredImage:
    url: str
    thumb_url: str
    width: int
    height: int


async def _read_limited(file: UploadFile, max_mb: int) -> bytes:
    data = await file.read(max_mb * 1024 * 1024 + 1)
    if len(data) > max_mb * 1024 * 1024:
        raise AppError(f"Each image must be {max_mb} MB or smaller", "file_too_large", 413)
    return data


def _open(data: bytes) -> Image.Image:
    try:
        # Only the PNG, JPEG and WebP decoders may ever look at uploaded bytes: other formats (TIFF, MPO, FPX, XBM…)
        # are refused before any of their parsers run, which keeps their bugs out of reach.
        probe = Image.open(io.BytesIO(data), formats=sorted(ALLOWED_FORMATS))
        fmt = probe.format
        probe.verify()  # structural check
        img = Image.open(io.BytesIO(data), formats=sorted(ALLOWED_FORMATS))
        img.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as e:
        raise AppError("Only PNG, JPG or WebP images are allowed", "invalid_file_type", 415) from e
    if fmt not in ALLOWED_FORMATS:
        raise AppError("Only PNG, JPG or WebP images are allowed", "invalid_file_type", 415)
    if img.width * img.height > MAX_PIXELS:
        raise AppError("Image dimensions are too large", "image_too_large", 413)
    if img.width < 100 or img.height < 100:
        raise AppError("Image must be at least 100 × 100 pixels", "image_too_small", 422)
    img = ImageOps.exif_transpose(img)
    return img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")


def _webp(img: Image.Image, max_side: int) -> tuple[bytes, int, int]:
    copy = img.copy()
    copy.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    copy.save(buf, "WEBP", quality=85, method=4)  # no exif/icc passed → metadata stripped
    return buf.getvalue(), copy.width, copy.height


async def store_image(file: UploadFile, folder: str, max_side: int = 1600, thumb_side: int = 400,
                      max_mb: int | None = None) -> StoredImage:
    data = await _read_limited(file, max_mb or settings.MAX_PRODUCT_IMAGE_MB)
    img = _open(data)
    name = secrets.token_hex(16)
    full, w, h = _webp(img, max_side)
    thumb, _, _ = _webp(img, thumb_side)
    url = storage.put(f"{folder}/{name}.webp", full)
    try:
        thumb_url = storage.put(f"{folder}/{name}_thumb.webp", thumb)
    except Exception:
        storage.delete(url)
        raise
    return StoredImage(url, thumb_url, w, h)


def delete_image(*urls: str | None) -> None:
    for u in urls:
        storage.delete(u)
