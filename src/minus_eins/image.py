"""Turns a phone photo into a small JPEG without metadata."""

import warnings
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()  # lets Pillow open HEIC from an iPhone

MAX_EDGE = 1280
JPEG_QUALITY = 85
# A tiny file must not unpack into gigabytes. 50 megapixels is more than a phone camera delivers.
# Pillow only warns above this limit (and fails at twice of it), so the warning becomes an error.
Image.MAX_IMAGE_PIXELS = 50_000_000


class PhotoUnreadable(Exception):
    """Not an image Pillow can open, or too large to be a phone photo."""


def prepare_photo(source: Path | bytes) -> bytes:
    """`source` is a file (CLI) or the uploaded bytes (later in the Lambda)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            return _prepare(source)
    except (
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as error:
        # FileNotFoundError is no photo problem: the caller named a wrong path.
        if isinstance(error, FileNotFoundError):
            raise
        raise PhotoUnreadable(type(error).__name__) from error


def _prepare(source: Path | bytes) -> bytes:
    with Image.open(BytesIO(source) if isinstance(source, bytes) else source) as original:
        # Phones store the rotation only as metadata. Rotate first, then drop it.
        picture = ImageOps.exif_transpose(original).convert("RGB")
    picture.thumbnail((MAX_EDGE, MAX_EDGE))

    # A new image built from pixels only, so no GPS position can travel along.
    clean = Image.new("RGB", picture.size)
    clean.paste(picture)

    buffer = BytesIO()
    clean.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()
