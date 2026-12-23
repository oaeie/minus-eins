from io import BytesIO

import pytest
from PIL import Image

from minus_eins.bild import MAX_KANTE, foto_vorbereiten

ORIENTIERUNG = 0x0112
GPS = 0x8825


@pytest.mark.parametrize("endung", ["jpg", "png", "heic"])
def test_wird_kleines_jpeg(tmp_path, endung):
    pfad = tmp_path / f"foto.{endung}"
    Image.new("RGB", (3000, 2000), "red").save(pfad)
    ergebnis = Image.open(BytesIO(foto_vorbereiten(pfad)))
    assert ergebnis.format == "JPEG"
    assert max(ergebnis.size) == MAX_KANTE


def test_dreht_richtig_und_entfernt_metadaten(tmp_path):
    pfad = tmp_path / "handy.jpg"
    exif = Image.Exif()
    exif[ORIENTIERUNG] = 6  # Handy hochkant gehalten
    exif[GPS] = {1: "N", 2: (50.0, 13.0, 0.0)}
    Image.new("RGB", (400, 200), "blue").save(pfad, exif=exif)
    assert Image.open(pfad).getexif().get_ifd(GPS)  # Gegenprobe: vorher war GPS da

    ergebnis = Image.open(BytesIO(foto_vorbereiten(pfad)))
    assert ergebnis.size == (200, 400)
    assert not ergebnis.getexif()
