"""Download Cricsheet archives and register files into ``DATA_RAW_DIR/cricsheet``.

Modes:
- ``missing`` (default): download only files that are absent or fail validation.
- ``update``: conditional request (If-Modified-Since / If-None-Match); replaces the file only if
  the server has a newer one.
- ``force``: always download again.

Each file is streamed to ``<name>.part``, size-limited, hashed, validated, and only then moved
into place, so a failed download never replaces a good file. ``manifest.json`` records the URL,
size, SHA-256, server Last-Modified/ETag, and download time of every file.
"""

import hashlib
import json
import logging
import os
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from app.ingest.archive import ArchiveError, validate_source_file
from app.ingest.http import (
    RETRYABLE_STATUS,
    DownloadError,
    HttpClient,
    RetryableError,
    UrllibHttpClient,
    with_retries,
)
from app.ingest.sources import RAW_SUBDIR, SourceFile

logger = logging.getLogger(__name__)

DownloadMode = Literal["missing", "update", "force"]
DownloadStatus = Literal["downloaded", "not_modified", "kept_existing", "failed"]

ACCEPTED_CONTENT_TYPES = {
    "archive": {"application/zip", "application/x-zip-compressed", "application/octet-stream"},
    "csv": {"text/csv", "text/plain", "application/csv", "application/octet-stream"},
}


@dataclass
class DownloadResult:
    key: str
    filename: str
    status: DownloadStatus
    message: str
    bytes: int | None = None
    sha256: str | None = None


@dataclass
class _Fetched:
    not_modified: bool
    bytes: int = 0
    sha256: str = ""
    content_type: str = ""
    last_modified: str | None = None
    etag: str | None = None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class Downloader:
    def __init__(
        self,
        raw_dir: Path,
        base_url: str,
        client: HttpClient | None = None,
        *,
        timeout_seconds: float = 60.0,
        attempts: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.directory = raw_dir / RAW_SUBDIR
        self.base_url = base_url.rstrip("/")
        self.client = client or UrllibHttpClient()
        self.timeout_seconds = timeout_seconds
        self.attempts = attempts
        self.sleep = sleep

    @property
    def manifest_path(self) -> Path:
        return self.directory / "manifest.json"

    def read_manifest(self) -> dict[str, dict]:
        try:
            return json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            logger.warning("Ignoring unreadable manifest %s", self.manifest_path)
            return {}

    def _write_manifest(self, manifest: dict[str, dict]) -> None:
        tmp = self.manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.manifest_path)

    def download_all(
        self, sources: list[SourceFile], mode: DownloadMode = "missing"
    ) -> list[DownloadResult]:
        return [self.download(source, mode) for source in sources]

    def download(
        self,
        source: SourceFile,
        mode: DownloadMode = "missing",
        validators: dict[str, str | None] | None = None,
    ) -> DownloadResult:
        """``validators`` (``last_modified``/``etag`` of the last processed version, e.g. from
        the database) make an ``update`` request conditional even without a local copy; a 304
        then means "unchanged since that version" and nothing is downloaded."""
        self.directory.mkdir(parents=True, exist_ok=True)
        destination = self.directory / source.filename
        manifest = self.read_manifest()
        entry = manifest.get(source.key, {})

        existing_valid = False
        if destination.exists():
            try:
                validate_source_file(source, destination)
                existing_valid = True
            except ArchiveError as exc:
                logger.warning(
                    "Existing %s is invalid (%s); downloading again", source.filename, exc
                )

        if mode == "missing" and existing_valid:
            return DownloadResult(
                source.key,
                source.filename,
                "kept_existing",
                "already present and valid",
                destination.stat().st_size,
                entry.get("sha256"),
            )

        headers: dict[str, str] = {}
        known = validators if validators is not None else (entry if existing_valid else {})
        if mode == "update":
            if known.get("last_modified"):
                headers["If-Modified-Since"] = known["last_modified"]
            if known.get("etag"):
                headers["If-None-Match"] = known["etag"]

        url = f"{self.base_url}/{source.path}"
        partial = destination.with_name(destination.name + ".part")
        try:
            fetched = with_retries(
                lambda: self._fetch(url, source, partial, headers),
                description=f"Download of {url}",
                attempts=self.attempts,
                sleep=self.sleep,
            )
            if fetched.not_modified:
                return DownloadResult(
                    source.key,
                    source.filename,
                    "not_modified",
                    "server copy unchanged",
                    destination.stat().st_size if existing_valid else None,
                    entry.get("sha256") if existing_valid else None,
                )
            description = validate_source_file(source, partial)
        except (DownloadError, ArchiveError) as exc:
            partial.unlink(missing_ok=True)
            logger.error("%s", exc)
            return DownloadResult(source.key, source.filename, "failed", str(exc))

        os.replace(partial, destination)
        manifest[source.key] = {
            "url": url,
            "filename": source.filename,
            "bytes": fetched.bytes,
            "sha256": fetched.sha256,
            "content_type": fetched.content_type,
            "last_modified": fetched.last_modified,
            "etag": fetched.etag,
            "downloaded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "validated": description,
        }
        self._write_manifest(manifest)
        return DownloadResult(
            source.key, source.filename, "downloaded", description, fetched.bytes, fetched.sha256
        )

    def _fetch(
        self, url: str, source: SourceFile, partial: Path, headers: dict[str, str]
    ) -> _Fetched:
        with self.client.stream(url, headers, self.timeout_seconds) as response:
            if response.status == 304 and headers:
                return _Fetched(not_modified=True)
            if response.status in RETRYABLE_STATUS:
                raise RetryableError(f"HTTP {response.status}")
            if response.status != 200:
                raise DownloadError(f"HTTP {response.status} for {url}")

            content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type not in ACCEPTED_CONTENT_TYPES[source.kind]:
                raise DownloadError(f"Unexpected content type {content_type!r} for {url}")
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > source.max_bytes:
                raise DownloadError(f"{url} is larger than the {source.max_bytes} byte limit")

            digest = hashlib.sha256()
            size = 0
            with partial.open("wb") as handle:
                for chunk in response.chunks:
                    size += len(chunk)
                    if size > source.max_bytes:
                        raise DownloadError(f"{url} exceeded the {source.max_bytes} byte limit")
                    digest.update(chunk)
                    handle.write(chunk)
            if declared and declared.isdigit() and int(declared) != size:
                raise RetryableError(f"truncated download ({size} of {declared} bytes)")
            return _Fetched(
                not_modified=False,
                bytes=size,
                sha256=digest.hexdigest(),
                content_type=content_type,
                last_modified=response.headers.get("last-modified"),
                etag=response.headers.get("etag"),
            )


def summarise(results: list[DownloadResult]) -> list[dict]:
    return [asdict(r) for r in results]


__all__ = ["DownloadMode", "DownloadResult", "Downloader", "_sha256", "summarise"]
