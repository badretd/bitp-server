from __future__ import annotations

import hashlib
import io
import os
import uuid
import warnings
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

MAX_PIXELS = 25_000_000
MAX_DIMENSION = 12_000
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}


class ScreenshotError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class SanitizedScreenshot:
    data: bytes
    sha256: str
    content_type: str = "image/webp"


def sanitize_screenshot(data: bytes, maximum_bytes: int) -> SanitizedScreenshot:
    if len(data) > maximum_bytes:
        raise ScreenshotError("SCREENSHOT_TOO_LARGE", "The uploaded screenshot is too large")
    if not data:
        raise ScreenshotError(
            "INVALID_SCREENSHOT", "The uploaded screenshot could not be processed"
        )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in ALLOWED_FORMATS:
                    raise ScreenshotError(
                        "UNSUPPORTED_SCREENSHOT_TYPE", "The screenshot type is not supported"
                    )
                width, height = image.size
                if (
                    width < 1
                    or height < 1
                    or width > MAX_DIMENSION
                    or height > MAX_DIMENSION
                    or width * height > MAX_PIXELS
                ):
                    raise ScreenshotError(
                        "INVALID_SCREENSHOT", "The screenshot dimensions are not supported"
                    )
                image.load()
                clean = image.convert("RGBA" if "A" in image.getbands() else "RGB")
                output = io.BytesIO()
                clean.save(output, format="WEBP", quality=90, method=4)
    except ScreenshotError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ScreenshotError(
            "INVALID_SCREENSHOT", "The uploaded screenshot could not be processed"
        ) from None
    sanitized = output.getvalue()
    return SanitizedScreenshot(sanitized, hashlib.sha256(sanitized).hexdigest())


def store_screenshot(root: Path, traveler_id: uuid.UUID, visit_id: uuid.UUID, data: bytes) -> str:
    relative = Path("visits") / str(traveler_id) / str(visit_id) / "screenshot.webp"
    destination = root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return relative.as_posix()


def delete_screenshot(root: Path, storage_key: str | None) -> None:
    if storage_key is None:
        return
    target = (root / storage_key).resolve()
    storage_root = root.resolve()
    if storage_root not in target.parents:
        return
    target.unlink(missing_ok=True)
