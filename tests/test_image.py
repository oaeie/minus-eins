from io import BytesIO

import pytest
from PIL import Image

from minus_eins.image import MAX_EDGE, prepare_photo

ORIENTATION = 0x0112
GPS = 0x8825


@pytest.mark.parametrize("extension", ["jpg", "png", "heic"])
def test_becomes_small_jpeg(tmp_path, extension):
    path = tmp_path / f"photo.{extension}"
    Image.new("RGB", (3000, 2000), "red").save(path)
    result = Image.open(BytesIO(prepare_photo(path)))
    assert result.format == "JPEG"
    assert max(result.size) == MAX_EDGE


def test_rotates_correctly_and_removes_metadata(tmp_path):
    path = tmp_path / "phone.jpg"
    exif = Image.Exif()
    exif[ORIENTATION] = 6  # phone held upright
    exif[GPS] = {1: "N", 2: (50.0, 13.0, 0.0)}
    Image.new("RGB", (400, 200), "blue").save(path, exif=exif)
    assert Image.open(path).getexif().get_ifd(GPS)  # sanity check: GPS was there before

    result = Image.open(BytesIO(prepare_photo(path)))
    assert result.size == (200, 400)
    assert not result.getexif()
