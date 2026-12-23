"""Turns a phone photo into a small JPEG without metadata."""

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()  # lets Pillow open HEIC from an iPhone

MAX_EDGE = 1280


def prepare_photo(path: Path) -> bytes:
    with Image.open(path) as original:
        # Phones store the rotation only as metadata. Rotate first, then drop it.
        picture = ImageOps.exif_transpose(original).convert("RGB")
    picture.thumbnail((MAX_EDGE, MAX_EDGE))

    # A new image built from pixels only, so no GPS position can travel along.
    clean = Image.new("RGB", picture.size)
    clean.paste(picture)

    buffer = BytesIO()
    clean.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()
