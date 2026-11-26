"""File storage for uploads (logo now, product images in Phase 3).

Security rules: allow-listed image types only, verified by magic bytes (not the client's
Content-Type or extension), size capped while streaming, random server-side filenames,
stored outside the code tree and served as static files. SVG is rejected because it can
carry script.
"""

import secrets
from pathlib import Path

from fastapi import UploadFile

from app.core.config import settings
from app.core.exceptions import AppError

IMAGE_SIGNATURES = {
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "webp": (b"RIFF",),  # plus "WEBP" at offset 8, checked below
}
CHUNK = 64 * 1024


def _detect_image(head: bytes) -> str | None:
    for ext, sigs in IMAGE_SIGNATURES.items():
        if any(head.startswith(s) for s in sigs):
            if ext == "webp" and head[8:12] != b"WEBP":
                continue
            return ext
    return None


def upload_root() -> Path:
    root = Path(settings.UPLOAD_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


async def save_image(file: UploadFile, folder: str) -> str:
    """Validate and store an image. Returns its public path, e.g. /uploads/branding/ab12.png."""
    if not folder.isidentifier():
        raise ValueError("invalid folder")
    max_bytes = settings.MAX_IMAGE_UPLOAD_MB * 1024 * 1024
    head = await file.read(16)
    ext = _detect_image(head)
    if ext is None:
        raise AppError("Only PNG, JPG or WebP images are allowed", "invalid_file_type", 415)

    target_dir = upload_root() / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(16)}.{ext}"
    target = target_dir / name
    size = len(head)
    try:
        with target.open("wb") as out:
            out.write(head)
            while chunk := await file.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise AppError(f"Image must be {settings.MAX_IMAGE_UPLOAD_MB} MB or smaller", "file_too_large", 413)
                out.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return f"/uploads/{folder}/{name}"


class LocalStorage:
    """Stores files under UPLOAD_DIR and serves them at /uploads/<key>.

    The rest of the app only uses put()/delete(), so an S3-compatible backend can replace this
    class (same two methods returning/accepting public URLs) without touching callers.
    """

    def put(self, key: str, data: bytes) -> str:
        parts = key.split("/")
        if any(not p or p in (".", "..") for p in parts):
            raise ValueError("invalid storage key")
        target = upload_root().joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return f"/uploads/{key}"

    def delete(self, public_path: str | None) -> None:
        delete_public_path(public_path)


def delete_public_path(public_path: str | None) -> None:
    """Remove a previously stored file; ignores anything outside the upload root."""
    if not public_path or not public_path.startswith("/uploads/"):
        return
    root = upload_root()
    p = (root / public_path.removeprefix("/uploads/")).resolve()
    if root in p.parents and p.is_file():
        p.unlink()


storage = LocalStorage()
