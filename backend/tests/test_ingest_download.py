"""Downloader and archive validation. All HTTP is faked; no network access is used."""

import io
import json
import zipfile
from contextlib import contextmanager

import pytest

from app.ingest.archive import ArchiveError, inspect_archive, iter_match_bytes, validate_csv
from app.ingest.download import Downloader
from app.ingest.http import HttpResponse, UrllibHttpClient
from app.ingest.sources import ARCHIVES, PEOPLE, MatchFormat
from tests.ingest_support import FIXTURES, fixture_bytes

TESTS = ARCHIVES[MatchFormat.TEST]


def zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


VALID_ZIP = zip_bytes({"1387604.json": fixture_bytes("1387604"), "README.txt": b"index"})
PEOPLE_CSV = (FIXTURES / "register" / "people.csv").read_bytes()


class FakeClient:
    """Replays queued responses: (status, headers, body) or an exception instance."""

    def __init__(self, *responses) -> None:
        self.responses = list(responses)
        self.requests: list[tuple[str, dict]] = []

    @contextmanager
    def stream(self, url, headers, timeout):
        self.requests.append((url, dict(headers)))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        status, response_headers, body = response
        yield HttpResponse(status, response_headers, iter([body[:1000], body[1000:]]))


def ok(body: bytes, content_type: str = "application/zip", **extra) -> tuple:
    return 200, {"content-type": content_type, "content-length": str(len(body)), **extra}, body


@pytest.fixture
def make_downloader(tmp_path):
    def make(*responses):
        client = FakeClient(*responses)
        sleeps: list[float] = []
        downloader = Downloader(tmp_path, "https://cricsheet.example", client, sleep=sleeps.append)
        return downloader, client, sleeps

    return make


def test_download_validates_hashes_and_records_manifest(make_downloader) -> None:
    downloader, client, _ = make_downloader(ok(VALID_ZIP, **{"last-modified": "Wed, 14 Oct 2026"}))
    result = downloader.download(TESTS)
    assert result.status == "downloaded"
    assert result.message == "1 match files"
    assert client.requests[0][0] == "https://cricsheet.example/downloads/tests_male_json.zip"
    path = downloader.directory / "tests_male_json.zip"
    assert path.read_bytes() == VALID_ZIP
    assert not (downloader.directory / "tests_male_json.zip.part").exists()
    manifest = json.loads(downloader.manifest_path.read_text())
    assert manifest["tests"]["bytes"] == len(VALID_ZIP)
    assert manifest["tests"]["last_modified"] == "Wed, 14 Oct 2026"
    assert len(manifest["tests"]["sha256"]) == 64


def test_existing_valid_file_is_not_downloaded_again(make_downloader) -> None:
    downloader, _, _ = make_downloader(ok(VALID_ZIP))
    downloader.download(TESTS)
    again, client, _ = make_downloader()  # no responses queued: any request would fail
    assert again.download(TESTS).status == "kept_existing"
    assert client.requests == []


def test_force_always_downloads_again(make_downloader) -> None:
    downloader, _, _ = make_downloader(ok(VALID_ZIP, **{"last-modified": "Mon, 1 Jan 2026"}))
    downloader.download(TESTS)
    forced, client, _ = make_downloader(ok(VALID_ZIP))
    assert forced.download(TESTS, "force").status == "downloaded"
    assert client.requests[0][1] == {}  # unconditional


def test_update_uses_conditional_request(make_downloader) -> None:
    first, _, _ = make_downloader(ok(VALID_ZIP, **{"last-modified": "Mon, 1 Jan 2026"}))
    first.download(TESTS)
    updater, client, _ = make_downloader((304, {}, b""))
    assert updater.download(TESTS, "update").status == "not_modified"
    assert client.requests[0][1] == {"If-Modified-Since": "Mon, 1 Jan 2026"}
    assert (updater.directory / "tests_male_json.zip").read_bytes() == VALID_ZIP


def test_update_replaces_file_when_server_has_newer_copy(make_downloader) -> None:
    first, _, _ = make_downloader(ok(VALID_ZIP, **{"last-modified": "Mon, 1 Jan 2026"}))
    first.download(TESTS)
    newer = zip_bytes({"1387604.json": fixture_bytes("1387604"), "352662.json": b"{}"})
    updater, _, _ = make_downloader(ok(newer, **{"last-modified": "Tue, 2 Jan 2026"}))
    result = updater.download(TESTS, "update")
    assert (result.status, result.message) == ("downloaded", "2 match files")
    assert json.loads(updater.manifest_path.read_text())["tests"]["last_modified"] == (
        "Tue, 2 Jan 2026"
    )


def test_transient_errors_are_retried_with_backoff(make_downloader) -> None:
    downloader, client, sleeps = make_downloader(
        (503, {}, b""), TimeoutError("timed out"), ok(VALID_ZIP)
    )
    assert downloader.download(TESTS).status == "downloaded"
    assert len(client.requests) == 3
    assert sleeps == [2.0, 4.0]


def test_retries_are_bounded(make_downloader) -> None:
    downloader, _, _ = make_downloader(OSError("reset"), OSError("reset"), OSError("reset"))
    result = downloader.download(TESTS)
    assert result.status == "failed"
    assert "after 3 attempts" in result.message
    assert not (downloader.directory / "tests_male_json.zip").exists()


def test_client_errors_are_not_retried(make_downloader) -> None:
    downloader, client, _ = make_downloader((404, {}, b""))
    result = downloader.download(TESTS)
    assert result.status == "failed" and "HTTP 404" in result.message
    assert len(client.requests) == 1


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (ok(b"<html>oops</html>", "text/html"), "Unexpected content type"),
        (ok(b"PK\x03\x04 definitely not a zip"), "not a zip archive"),
        (ok(zip_bytes({"README.txt": b"x"})), "no match JSON files"),
        (ok(zip_bytes({"../evil.json": b"{}"})), "unsafe member path"),
    ],
)
def test_invalid_downloads_are_rejected_and_never_replace_good_files(
    make_downloader, response, message
) -> None:
    good, _, _ = make_downloader(ok(VALID_ZIP))
    good.download(TESTS)
    downloader, _, _ = make_downloader(response)
    result = downloader.download(TESTS, "force")
    assert result.status == "failed" and message in result.message
    assert (downloader.directory / "tests_male_json.zip").read_bytes() == VALID_ZIP
    assert not (downloader.directory / "tests_male_json.zip.part").exists()


def test_truncated_and_oversized_downloads(make_downloader) -> None:
    truncated = (200, {"content-type": "application/zip", "content-length": "999999"}, VALID_ZIP)
    downloader, _, _ = make_downloader(truncated, truncated, truncated)
    assert "truncated" in downloader.download(TESTS).message

    huge = (200, {"content-type": "application/zip", "content-length": str(10**12)}, b"")
    downloader, _, _ = make_downloader(huge)
    assert "byte limit" in downloader.download(TESTS).message


def test_csv_download_validates_columns(make_downloader) -> None:
    downloader, _, _ = make_downloader(ok(PEOPLE_CSV, "text/csv; charset=utf-8"))
    assert downloader.download(PEOPLE).status == "downloaded"
    bad, _, _ = make_downloader(ok(b"identifier,nom\nabcdef12,X\n", "text/csv"))
    assert "missing required columns" in bad.download(PEOPLE, "force").message


def test_real_client_refuses_plain_http() -> None:
    with (
        pytest.raises(Exception, match="non-HTTPS"),
        UrllibHttpClient().stream("http://cricsheet.org/x", {}, 1),
    ):
        pass  # pragma: no cover


# --- archive validation ----------------------------------------------------------------------


def test_inspect_archive_lists_only_match_members(tmp_path) -> None:
    path = tmp_path / "a.zip"
    path.write_bytes(
        zip_bytes(
            {
                "2.json": b"{}",
                "10.json": b"{}",
                "README.txt": b"",
                "LICENSE.txt": b"",
                "notes.md": b"",
            }
        )
    )
    inventory = inspect_archive(path)
    assert inventory.match_members == ["2.json", "10.json"]
    assert inventory.has_readme and inventory.unexpected_members == ["notes.md"]


@pytest.mark.parametrize("name", ["../x.json", "/abs.json", "C:/x.json", "a\\..\\b.json"])
def test_path_traversal_members_are_rejected(tmp_path, name: str) -> None:
    path = tmp_path / "a.zip"
    path.write_bytes(zip_bytes({name: b"{}", "1.json": b"{}"}))
    with pytest.raises(ArchiveError, match="unsafe"):
        inspect_archive(path)


def test_compression_bombs_are_rejected(tmp_path) -> None:
    path = tmp_path / "bomb.zip"
    path.write_bytes(zip_bytes({"1.json": b"0" * 5_000_000}))
    with pytest.raises(ArchiveError, match="suspicious size"):
        inspect_archive(path)


def test_crc_corruption_is_detected(tmp_path) -> None:
    data = bytearray(zip_bytes({"1.json": b'{"a": "' + b"x1y2" * 200 + b'"}'}))
    data[60] ^= 0xFF  # flip a byte inside the compressed member data
    path = tmp_path / "corrupt.zip"
    path.write_bytes(bytes(data))
    with pytest.raises(ArchiveError):
        inspect_archive(path)


def test_iter_match_bytes_refuses_unvalidated_names(tmp_path) -> None:
    path = tmp_path / "a.zip"
    path.write_bytes(zip_bytes({"1.json": b"{}", "x.txt": b""}))
    assert list(iter_match_bytes(path, ["1.json"])) == [("1.json", b"{}")]
    with pytest.raises(ArchiveError):
        list(iter_match_bytes(path, ["x.txt"]))


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "is empty"),
        (b"identifier,name,unique_name\n", "no data rows"),
        (b"identifier,name,unique_name\nabcdef12,A\n", "has 2 fields"),
        (b"identifier,name,unique_name\n\xff\xfe,x,y\n", "not valid UTF-8"),
    ],
)
def test_csv_validation(tmp_path, content: bytes, message: str) -> None:
    path = tmp_path / "people.csv"
    path.write_bytes(content)
    with pytest.raises(ArchiveError, match=message):
        validate_csv(PEOPLE, path)
