"""The image build downloads fonts and tools. A busy server is asked again; wrong bytes never pass."""
import re
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from scripts import bundle_cjk_fonts as bundle

BACKEND = Path(__file__).resolve().parents[1]


def _busy(code):
    return HTTPError("https://fonts.test/a", code, "Backend.max_conn reached", {}, None)


def _server(monkeypatch, *answers):
    answers, waits = list(answers), []

    def urlopen(url, timeout):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return BytesIO(answer)

    monkeypatch.setattr(bundle, "urlopen", urlopen)
    monkeypatch.setattr(bundle.time, "sleep", waits.append)
    return waits


def test_a_busy_or_unreachable_font_server_is_asked_again_with_growing_waits(monkeypatch):
    waits = _server(monkeypatch, _busy(503), URLError("reset"), TimeoutError(), b"font")
    assert bundle._download("https://fonts.test/a", limit=10, timeout=1) == b"font"
    assert waits == list(bundle.RETRY_WAITS[:3]) == sorted(waits)


def test_a_server_that_stays_busy_fails_the_build(monkeypatch):
    tries = len(bundle.RETRY_WAITS) + 1
    waits = _server(monkeypatch, *[_busy(503)] * tries)
    with pytest.raises(HTTPError):
        bundle._download("https://fonts.test/a", limit=10, timeout=1)
    assert waits == list(bundle.RETRY_WAITS)


def test_a_missing_file_or_too_many_bytes_is_not_asked_for_again(monkeypatch):
    waits = _server(monkeypatch, _busy(404), b"x" * 11)
    with pytest.raises(HTTPError):
        bundle._download("https://fonts.test/a", limit=10, timeout=1)
    with pytest.raises(RuntimeError, match="bound"):
        bundle._download("https://fonts.test/a", limit=10, timeout=1)
    assert waits == []


def test_downloaded_bytes_must_match_the_pinned_digest(monkeypatch, tmp_path):
    monkeypatch.setattr(bundle, "BUNDLED_FONT_ROOT", tmp_path)
    _server(monkeypatch, _busy(503), b"other bytes")
    with pytest.raises(RuntimeError, match="pinned digest"):
        bundle.bundle()
    assert list(tmp_path.iterdir()) == []


def test_every_curl_download_of_the_image_build_retries():
    text = (BACKEND / "Dockerfile").read_text(encoding="utf-8")
    downloads = [line for line in text.splitlines() if re.search(r"(?:&&|RUN) curl ", line)]
    assert len(downloads) == 2
    assert all("--retry 5 --retry-all-errors" in line for line in downloads), downloads
