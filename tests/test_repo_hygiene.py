"""The repo is public: no versioned image may carry a GPS position.

gitleaks reads text, not EXIF. This test opens every image git tracks, including staged new ones.
"""

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

import minus_eins.image  # noqa: F401  (registers the HEIC opener)

ROOT = Path(__file__).parent.parent
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}
GPS = 0x8825

# The made-up test photo for the e2e test carries GPS on purpose. Pinned by content, so a real
# photo saved under the same name still fails.
ALLOWED_WITH_GPS = {
    "app/e2e/fixtures/photo-with-gps.jpg": (
        "1d3939403eb8aacaa64db56eaf39afe3bcf8afc3bd5908d94e87c1c09cf44f88"
    ),
}


def tracked_images() -> list[str]:
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("kein Git-Checkout")
    files = subprocess.run(
        ["git", "ls-files", "--cached"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    return [f for f in files if Path(f).suffix.lower() in IMAGE_SUFFIXES]


def test_no_tracked_image_has_a_gps_position():
    offenders = []
    for name in tracked_images():
        path = ROOT / name
        with Image.open(path) as picture:
            has_gps = bool(picture.getexif().get_ifd(GPS))
        if not has_gps:
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if ALLOWED_WITH_GPS.get(name) != digest:
            offenders.append(name)
    assert offenders == [], f"Bilder mit GPS-Position im Repo: {offenders}"


def test_the_allowed_fixture_still_exists():
    """Keeps the allowlist honest: a stale entry would hide nothing, but should be removed."""
    for name in ALLOWED_WITH_GPS:
        assert (ROOT / name).exists(), name
