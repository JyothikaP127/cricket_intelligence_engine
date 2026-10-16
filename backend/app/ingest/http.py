"""Minimal HTTP client (stdlib only) with timeouts and bounded retries.

The downloader depends on the ``HttpClient`` protocol, so tests substitute a fake client and
never touch the network.
"""

import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Protocol, TypeVar

from app import __version__

logger = logging.getLogger(__name__)

USER_AGENT = f"cricket-intelligence/{__version__} (+https://github.com/JyothikaP127/cricket_intelligence_engine)"
CHUNK_SIZE = 1024 * 256
RETRYABLE_STATUS = {429, 500, 502, 503, 504}

T = TypeVar("T")


class DownloadError(Exception):
    """A download failed permanently (after any retries)."""


@dataclass
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    chunks: Iterator[bytes] = field(default_factory=lambda: iter(()))


class HttpClient(Protocol):
    def stream(self, url: str, headers: Mapping[str, str], timeout: float):  # pragma: no cover
        """Context manager yielding an ``HttpResponse``. Raises ``OSError`` on network errors."""
        ...


class UrllibHttpClient:
    """Real client. Only https URLs are allowed."""

    @contextmanager
    def stream(self, url: str, headers: Mapping[str, str], timeout: float):
        if not url.startswith("https://"):
            raise DownloadError(f"Refusing non-HTTPS URL: {url}")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})  # noqa: S310
        try:
            response = urllib.request.urlopen(request, timeout=timeout)  # noqa: S310
        except urllib.error.HTTPError as exc:
            # 304 and 4xx/5xx arrive as HTTPError; expose them as ordinary responses.
            with exc:
                yield HttpResponse(exc.code, {k.lower(): v for k, v in exc.headers.items()})
            return
        with response:

            def chunks() -> Iterator[bytes]:
                while chunk := response.read(CHUNK_SIZE):
                    yield chunk

            headers_lower = {k.lower(): v for k, v in response.headers.items()}
            yield HttpResponse(response.status, headers_lower, chunks())


def with_retries(
    action: Callable[[], T],
    *,
    description: str,
    attempts: int = 3,
    backoff_seconds: float = 2.0,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Run ``action``; retry on ``OSError``/``RetryableError`` with exponential backoff."""
    for attempt in range(1, attempts + 1):
        try:
            return action()
        except (OSError, RetryableError) as exc:
            if attempt == attempts:
                raise DownloadError(
                    f"{description} failed after {attempts} attempts: {exc}"
                ) from exc
            delay = backoff_seconds * 2 ** (attempt - 1)
            logger.warning("%s failed (%s); retrying in %.0fs", description, exc, delay)
            sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover


class RetryableError(Exception):
    """A transient server response (e.g. 503) worth retrying."""
