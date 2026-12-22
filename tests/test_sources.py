import pytest

from reelscribe.errors import SourceError
from reelscribe.sources import resolve_source
from reelscribe.sources.gdrive import parse_drive_id
from reelscribe.sources.loom import parse_loom_id

LOOM_ID = "0123456789abcdef0123456789abcdef"
DRIVE_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz_-12345"


@pytest.mark.parametrize("url", [
    f"https://www.loom.com/share/{LOOM_ID}",
    f"https://www.loom.com/share/{LOOM_ID}?sid=abc",
    f"https://loom.com/embed/{LOOM_ID}",
    f"https://www.loom.com/share/Weekly-Demo-Updates-{LOOM_ID}",
])
def test_loom_ids(url):
    assert parse_loom_id(url) == LOOM_ID


@pytest.mark.parametrize("url", [
    f"https://drive.google.com/file/d/{DRIVE_ID}/view?usp=sharing",
    f"https://drive.google.com/open?id={DRIVE_ID}",
    f"https://drive.google.com/uc?export=download&id={DRIVE_ID}",
    DRIVE_ID,
])
def test_drive_ids(url):
    assert parse_drive_id(url) == DRIVE_ID


def test_resolution(settings, video):
    assert resolve_source(f"https://www.loom.com/share/{LOOM_ID}", settings)[0].name == "loom"
    assert resolve_source(f"https://drive.google.com/file/d/{DRIVE_ID}/view", settings)[0].name == "gdrive"
    assert resolve_source("https://cdn.example.com/a.mp4", settings)[0].name == "http"
    assert resolve_source(str(video), settings)[0].name == "local"
    src, ref = resolve_source(f"gdrive:{DRIVE_ID}", settings)
    assert src.name == "gdrive" and ref == DRIVE_ID
    with pytest.raises(SourceError):
        resolve_source("/does/not/exist.mp4", settings)


def test_local_fetch_uses_file_in_place(settings, video, tmp_path):
    src, ref = resolve_source(str(video), settings)
    media = src.fetch(ref, tmp_path / "dest")
    assert media.path == video.resolve() and media.title == "Team Sync"
    assert not (tmp_path / "dest").exists()


def test_gdrive_auth_mode(settings, tmp_path):
    src, _ = resolve_source(f"gdrive:{DRIVE_ID}", settings)
    src.config["oauth_token_file"] = str(tmp_path / "none.json")
    assert src._mode() == "public"
    src.config["api_key"] = "k"
    assert src._mode() == "api_key"
