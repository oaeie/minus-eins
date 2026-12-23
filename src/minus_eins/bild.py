"""Macht aus einem Handyfoto ein kleines JPEG ohne Metadaten."""

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()  # damit Pillow auch HEIC vom iPhone öffnet

MAX_KANTE = 1280


def foto_vorbereiten(pfad: Path) -> bytes:
    with Image.open(pfad) as original:
        # Handys speichern die Drehung nur als Metadatum. Erst drehen, dann wegwerfen.
        bild = ImageOps.exif_transpose(original).convert("RGB")
    bild.thumbnail((MAX_KANTE, MAX_KANTE))

    # Neues Bild nur aus Pixeln: So kann keine GPS-Position mitwandern.
    sauber = Image.new("RGB", bild.size)
    sauber.paste(bild)

    puffer = BytesIO()
    sauber.save(puffer, format="JPEG", quality=85)
    return puffer.getvalue()
