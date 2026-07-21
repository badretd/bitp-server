import io

import pytest
from PIL import Image

from app.services.screenshots import ScreenshotError, sanitize_screenshot


def image_bytes(image_format: str = "PNG") -> bytes:
    output = io.BytesIO()
    image = Image.new("RGB", (8, 6), (20, 40, 60))
    image.save(output, format=image_format, comment=b"untrusted metadata")
    return output.getvalue()


def test_valid_image_is_reencoded_as_metadata_free_webp() -> None:
    sanitized = sanitize_screenshot(image_bytes(), 1024 * 1024)

    with Image.open(io.BytesIO(sanitized.data)) as image:
        assert image.format == "WEBP"
        assert image.size == (8, 6)
        assert not image.info.get("comment")
    assert len(sanitized.sha256) == 64


@pytest.mark.parametrize("data", [b"not an image", b"<svg></svg>"])
def test_invalid_or_active_content_is_rejected(data: bytes) -> None:
    with pytest.raises(ScreenshotError, match="could not be processed"):
        sanitize_screenshot(data, 1024)


def test_oversized_image_is_rejected_before_decoding() -> None:
    with pytest.raises(ScreenshotError) as error:
        sanitize_screenshot(image_bytes(), 2)

    assert error.value.code == "SCREENSHOT_TOO_LARGE"
