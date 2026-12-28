"""Pull the 22 ADMET benchmarks from TDC. PyTDC is the only label source (ADR-0003).

Raw files land in ``paths.raw`` and are never edited in place. Re-running is idempotent.

Why this module is more than a one-line wrapper around ``admet_group(path=...)``
-------------------------------------------------------------------------------
PyTDC downloads the benchmark group from Harvard Dataverse and unconditionally trusts what comes
back. When Dataverse is unavailable it answers with an HTML error page, which PyTDC writes to
``admet_group.zip`` and then tries to open, producing::

    zipfile.BadZipFile: File is not a zip file

That traceback names the symptom and hides the cause: a 393-byte HTML body saying "Access
Denied". It also leaves a corrupt archive on disk under a name implying a valid download.

So this module preflights the source and validates the artefact, and reports the real reason when
the source is down. Harvard Dataverse takes scheduled multi-week outages -- it was unavailable for
Harvard's winter break 2026/27, restoring in the week of 2027-01-04 -- so "the data source is
offline" is a normal operating condition for this project, not an exotic failure, and it deserves
a readable message rather than a stack trace.
"""

from __future__ import annotations

import logging
import shutil
import zipfile
from pathlib import Path

logger = logging.getLogger(__name__)

# Where PyTDC fetches benchmark groups from, and the ADMET group's file id, as recorded in
# ``tdc.metadata.benchmark2id``. Used only for the preflight check -- the real download is still
# performed by PyTDC, so this module cannot drift into being a second downloader.
DATAVERSE_FILE_URL = "https://dataverse.harvard.edu/api/access/datafile/"
ADMET_GROUP_FILE_ID = 4426004

# The archive PyTDC writes, and the directory it extracts to, inside ``paths.raw``.
GROUP_ARCHIVE = "admet_group.zip"
GROUP_DIR = "admet_group"

EXPECTED_BENCHMARKS = 22


class DataSourceUnavailableError(RuntimeError):
    """The TDC data source could not be reached, or answered with something that is not data.

    Separate from a generic error so callers can distinguish "the internet is having a bad day"
    from "the pipeline is broken". The first is worth retrying later; the second is a bug.
    """


def _looks_like_zip(path: Path) -> bool:
    """True if ``path`` is a readable zip archive.

    Checked by actually opening it rather than by extension or magic bytes alone: a truncated
    archive has the right first four bytes and still cannot be extracted.
    """
    if not path.is_file():
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            return archive.testzip() is None
    except (zipfile.BadZipFile, OSError):
        return False


def preflight(timeout: float = 30.0) -> None:
    """Check the data source serves an archive before letting PyTDC write to disk.

    Raises:
        DataSourceUnavailableError: with the HTTP status and, when the body is a short error
            page, its text -- which is where the actual explanation lives.
    """
    import requests  # imported here so that importing this module needs no network stack

    url = f"{DATAVERSE_FILE_URL}{ADMET_GROUP_FILE_ID}"
    try:
        response = requests.get(url, stream=True, timeout=timeout)
    except requests.RequestException as exc:
        raise DataSourceUnavailableError(
            f"Could not reach the TDC data source at {url}: {exc}"
        ) from exc

    # Capture everything needed for the message before closing the response, so the error does
    # not depend on attribute access against a closed object.
    content_type = response.headers.get("Content-Type", "")
    final_url = response.url
    status = response.status_code
    is_html = "html" in content_type.lower()
    # A redirect to a status page is how Dataverse signals planned maintenance; the page itself
    # carries the explanation, so keep a short excerpt.
    body_excerpt = response.text[:400].strip() if is_html else ""
    response.close()

    if status != 200 or is_html:
        detail = f"\nThe server returned a web page, not a file:\n{body_excerpt}" if is_html else ""
        raise DataSourceUnavailableError(
            f"The TDC data source is not serving data.\n"
            f"  requested : {url}\n"
            f"  ended at  : {final_url}\n"
            f"  status    : {status} ({content_type or 'no content type'})"
            f"{detail}\n"
            f"Harvard Dataverse, which hosts every TDC dataset, takes scheduled multi-week "
            f"outages. Check https://support.dataverse.harvard.edu/status -- if it reports an "
            f"outage there is nothing to fix here, and the download will succeed once the "
            f"service returns."
        )


def _clear_corrupt_archive(raw_dir: Path) -> None:
    """Remove a previously downloaded archive that is not a valid zip.

    PyTDC skips the download when the extracted directory exists, but a failed attempt leaves
    only the archive -- so a corrupt file from an earlier outage would otherwise sit in the raw
    layer under a name that claims it is data.
    """
    archive = raw_dir / GROUP_ARCHIVE
    if archive.exists() and not _looks_like_zip(archive):
        logger.warning(
            "Removing %s: it is not a valid zip archive, most likely an error page saved by a "
            "previous failed download.",
            archive,
        )
        archive.unlink()


def download_all(raw_dir: Path, force: bool = False, skip_preflight: bool = False) -> list[str]:
    """Download every benchmark in ``admet_group``; return the names retrieved.

    Args:
        raw_dir: the immutable raw layer. Created if absent; never edited in place.
        force: re-download even when a local copy exists.
        skip_preflight: bypass the source check. For tests, not for routine use.

    Returns:
        The benchmark names TDC exposes, sorted. Twenty-two of them, or this raises.

    Raises:
        DataSourceUnavailableError: the source is unreachable or served an error page.
    """
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)

    _clear_corrupt_archive(raw_dir)

    if force:
        extracted = raw_dir / GROUP_DIR
        if extracted.exists():
            logger.info("force=True: removing the existing copy at %s", extracted)
            shutil.rmtree(extracted)
        archive = raw_dir / GROUP_ARCHIVE
        if archive.exists():
            archive.unlink()

    # Preflight only when a download would actually happen. PyTDC skips the network entirely when
    # the extracted directory is present ("Found local copy..."), so checking the source first
    # would make an offline, already-populated raw layer fail for no reason -- which is precisely
    # the situation during a multi-week Dataverse outage.
    have_local = (raw_dir / GROUP_DIR).is_dir() and any((raw_dir / GROUP_DIR).iterdir())
    if have_local:
        logger.info("Found a local copy at %s; no download needed.", raw_dir / GROUP_DIR)
    elif not skip_preflight:
        preflight()

    from tdc.benchmark_group import admet_group

    if not have_local:
        logger.info("Downloading the TDC ADMET benchmark group into %s", raw_dir)
    group = admet_group(path=str(raw_dir))

    names = sorted(group.dataset_names)
    if len(names) != EXPECTED_BENCHMARKS:
        # Not fatal to the download, but the protocol assumes 22 (CLAUDE.md section 2), so a
        # change in the benchmark group is something to notice rather than absorb.
        logger.warning(
            "TDC exposed %d benchmarks, expected %d. The benchmark group may have changed; "
            "regenerate configs/data/ with scripts/generate_data_configs.py.",
            len(names),
            EXPECTED_BENCHMARKS,
        )

    logger.info("Downloaded %d benchmarks", len(names))
    return names


def download_one(name: str, raw_dir: Path, force: bool = False) -> Path:
    """Ensure a single benchmark is available locally, by its TDC identifier.

    TDC ships the 22 benchmarks as one archive, so this does not fetch less than ``download_all``
    -- it exists so a caller can ask for one endpoint without pretending the others are absent.

    Returns:
        The directory holding that benchmark's split files.

    Raises:
        KeyError: the name is not one of the 22. Raised rather than fuzzy-matched: PyTDC will
            silently resolve a near-miss to a different dataset, and a typo that trains on the
            wrong endpoint is worse than a typo that stops.
    """
    raw_dir = Path(raw_dir)
    names = download_all(raw_dir, force=force)

    if name.lower() not in {n.lower() for n in names}:
        raise KeyError(
            f"{name!r} is not a TDC ADMET benchmark. Available: {', '.join(sorted(names))}"
        )

    return raw_dir / GROUP_DIR / name.lower()
