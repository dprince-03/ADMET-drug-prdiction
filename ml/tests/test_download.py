"""Tests for the TDC download guard.

These are not hypothetical cases. Every one of them reproduces something observed on
2026-12-24, when Harvard Dataverse began its winter-break outage mid-session: the API answered
403, redirected to a status page, and PyTDC wrote the resulting 393-byte HTML body to
``admet_group.zip`` before failing with ``BadZipFile: File is not a zip file``.

No network access: the HTTP layer is stubbed, so these run in CI and offline.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import ClassVar

import pytest

from admet.data import download as dl


class _FakeResponse:
    """The parts of ``requests.Response`` that ``preflight`` actually touches."""

    def __init__(
        self,
        status_code: int = 200,
        content_type: str = "application/zip",
        text: str = "",
        url: str = "https://dataverse.harvard.edu/api/access/datafile/4426004",
    ) -> None:
        self.status_code = status_code
        self.headers = {"Content-Type": content_type}
        self.text = text
        self.url = url
        self.closed = False

    def close(self) -> None:
        self.closed = True


# The exact body Dataverse served during the outage, trimmed.
ACCESS_DENIED_HTML = (
    "<HTML><HEAD>\n<TITLE>Access Denied</TITLE>\n</HEAD><BODY>\n<H1>Access Denied</H1>\n"
    'You don\'t have permission to access "http://support.dataverse.harvard.edu/status"'
)


def _stub_get(monkeypatch: pytest.MonkeyPatch, response: _FakeResponse) -> dict[str, object]:
    """Replace ``requests.get`` for the duration of a test; record the call."""
    import requests

    seen: dict[str, object] = {}

    def fake_get(url: str, **kwargs: object) -> _FakeResponse:
        seen["url"] = url
        seen["kwargs"] = kwargs
        return response

    monkeypatch.setattr(requests, "get", fake_get)
    return seen


def test_preflight_accepts_an_archive(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 200 with a non-HTML content type is allowed through."""
    _stub_get(monkeypatch, _FakeResponse())
    dl.preflight()  # must not raise


def test_preflight_rejects_an_html_error_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real outage case: HTTP 403 redirected to a status page, body is HTML.

    PyTDC would save this as a .zip. The guard must refuse it instead.
    """
    _stub_get(
        monkeypatch,
        _FakeResponse(
            status_code=403,
            content_type="text/html",
            text=ACCESS_DENIED_HTML,
            url="https://support.dataverse.harvard.edu:443/status",
        ),
    )
    with pytest.raises(dl.DataSourceUnavailableError) as excinfo:
        dl.preflight()

    message = str(excinfo.value)
    # The message must carry the cause, not merely the symptom.
    assert "403" in message
    assert "Access Denied" in message
    assert "support.dataverse.harvard.edu" in message
    assert "status" in message


def test_preflight_rejects_html_served_with_status_200(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 200 is not sufficient. Some interception returns a login or error page with 200."""
    _stub_get(monkeypatch, _FakeResponse(content_type="text/html", text="<html>nope</html>"))
    with pytest.raises(dl.DataSourceUnavailableError):
        dl.preflight()


def test_preflight_wraps_a_connection_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """A dropped connection becomes DataSourceUnavailableError, not a bare RequestException."""
    import requests

    def fake_get(url: str, **kwargs: object) -> _FakeResponse:
        raise requests.ConnectionError("name resolution failed")

    monkeypatch.setattr(requests, "get", fake_get)
    with pytest.raises(dl.DataSourceUnavailableError, match="Could not reach"):
        dl.preflight()


def test_preflight_closes_the_response(monkeypatch: pytest.MonkeyPatch) -> None:
    """The streamed response is released even on the failure path."""
    response = _FakeResponse(status_code=403, content_type="text/html", text="<html>x</html>")
    _stub_get(monkeypatch, response)
    with pytest.raises(dl.DataSourceUnavailableError):
        dl.preflight()
    assert response.closed


def test_looks_like_zip_rejects_the_error_page(tmp_path: Path) -> None:
    """The 393-byte HTML body PyTDC saved as admet_group.zip is not a zip."""
    bad = tmp_path / dl.GROUP_ARCHIVE
    bad.write_text(ACCESS_DENIED_HTML)
    assert dl._looks_like_zip(bad) is False


def test_looks_like_zip_accepts_a_real_archive(tmp_path: Path) -> None:
    good = tmp_path / dl.GROUP_ARCHIVE
    with zipfile.ZipFile(good, "w") as archive:
        archive.writestr("caco2_wang/train_val.csv", "Drug_ID,Drug,Y\n")
    assert dl._looks_like_zip(good) is True


def test_looks_like_zip_rejects_a_truncated_archive(tmp_path: Path) -> None:
    """Right magic bytes, unreadable contents -- which an extension check would pass."""
    good = tmp_path / "full.zip"
    with zipfile.ZipFile(good, "w") as archive:
        archive.writestr("a.csv", "x" * 5000)
    truncated = tmp_path / dl.GROUP_ARCHIVE
    truncated.write_bytes(good.read_bytes()[:200])
    assert dl._looks_like_zip(truncated) is False


def test_corrupt_archive_is_removed(tmp_path: Path) -> None:
    """A failed download must not be left behind under a name implying valid data."""
    bad = tmp_path / dl.GROUP_ARCHIVE
    bad.write_text(ACCESS_DENIED_HTML)
    dl._clear_corrupt_archive(tmp_path)
    assert not bad.exists()


def test_valid_archive_is_kept(tmp_path: Path) -> None:
    """Idempotence: a good archive survives, so re-running does not re-download."""
    good = tmp_path / dl.GROUP_ARCHIVE
    with zipfile.ZipFile(good, "w") as archive:
        archive.writestr("a.csv", "Drug_ID,Drug,Y\n")
    dl._clear_corrupt_archive(tmp_path)
    assert good.exists()


def test_download_one_rejects_an_unknown_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A typo must stop, not fuzzy-match.

    PyTDC resolves near-misses silently, so ``caco2_wan`` would happily return a dataset. A typo
    that trains on the wrong endpoint is far worse than one that raises.
    """
    monkeypatch.setattr(dl, "download_all", lambda *a, **k: ["caco2_wang", "dili"])
    with pytest.raises(KeyError, match="not a TDC ADMET benchmark"):
        dl.download_one("caco2_wan", tmp_path)


def test_local_copy_skips_the_source_check(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An already-populated raw layer must not consult the network.

    Regression test. The first version of download_all preflighted before checking for a local
    copy, so a fully populated raw layer still failed while Dataverse was down -- exactly the
    situation the local copy exists to survive.
    """
    extracted = tmp_path / dl.GROUP_DIR / "caco2_wang"
    extracted.mkdir(parents=True)
    (extracted / "train_val.csv").write_text("Drug_ID,Drug,Y\na,CCO,1.0\n")

    def explode(*args: object, **kwargs: object) -> None:
        raise AssertionError("preflight must not run when a local copy exists")

    monkeypatch.setattr(dl, "preflight", explode)

    class _Group:
        dataset_names: ClassVar[list[str]] = [f"ds{i}" for i in range(22)]

    import sys
    import types

    module = types.ModuleType("tdc.benchmark_group")
    module.admet_group = lambda path: _Group()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "tdc.benchmark_group", module)

    names = dl.download_all(tmp_path)
    assert len(names) == 22
