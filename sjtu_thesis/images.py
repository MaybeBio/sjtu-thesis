"""Page-image fetching: availability polling, validation and resume.

The server generates page images asynchronously, so a 404 is normal for a few
seconds after a thesis is first opened. ``ensure_all`` keeps retrying the
unfinished pages with a growing delay and reports exactly which pages never
arrived, instead of silently producing a short PDF.
"""

from __future__ import annotations

import io
import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image

from .client import Client
from .errors import CampusNetworkRequired, ImageNotReady
from .models import ReadSession
from .reader import READER_BASE, image_url

MIN_JPEG_BYTES = 5000
MAX_RETRY_DELAY = 10.0


def validate_jpeg(data: bytes) -> bool:
    if not data.startswith(b"\xff\xd8") or len(data) <= MIN_JPEG_BYTES:
        return False
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
    except Exception:
        return False
    return True


def _page_path(workdir: Path, page: int) -> Path:
    return Path(workdir) / f"P01_{page:05d}.jpg"


def _cached_ok(path: Path) -> bool:
    try:
        return validate_jpeg(path.read_bytes())
    except OSError:
        return False


class PageFetcher:
    """Downloads every page of one thesis, waiting for the server to catch up."""

    def __init__(
        self,
        client: Client,
        read: ReadSession,
        workdir: Path,
        *,
        workers: int = 2,
        timeout: float = 120.0,
        retry_delay: float = 3.0,
        referer: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._read = read
        self._workdir = Path(workdir)
        self._workers = max(1, workers)
        self._timeout = timeout
        self._retry_delay = retry_delay
        self._referer = referer or f"{READER_BASE}pdfindex.jsp?fid={read.fid}"
        self._sleep = sleep
        self._clock = clock

    # -- internals ---------------------------------------------------------
    def _fetch(self, page: int) -> tuple[int, bool]:
        url = image_url(self._read.store_prefix, page)
        try:
            data = self._client.get_image(url, self._referer)
        except (ImageNotReady, CampusNetworkRequired):
            raise
        except Exception:
            return page, False
        target = _page_path(self._workdir, page)
        tmp = target.with_suffix(".part")
        tmp.write_bytes(data)
        os.replace(tmp, target)
        return page, True

    def _round(self, pages: list[int]) -> tuple[list[int], list[int]]:
        done: list[int] = []
        failed: list[int] = []
        with ThreadPoolExecutor(max_workers=self._workers) as pool:
            futures = {pool.submit(self._fetch, n): n for n in pages}
            for future in as_completed(futures):
                try:
                    page, ok = future.result()
                except CampusNetworkRequired:
                    raise
                except Exception:
                    page, ok = futures[future], False
                (done if ok else failed).append(page)
        return sorted(done), sorted(failed)

    # -- public ------------------------------------------------------------
    def ensure_all(self) -> tuple[list[int], list[int]]:
        """Return ``(ok_pages, missing_pages)``; ok pages are on disk."""
        self._workdir.mkdir(parents=True, exist_ok=True)
        total = self._read.page_total
        ok: list[int] = []
        pending: list[int] = []
        for page in range(1, total + 1):
            if _cached_ok(_page_path(self._workdir, page)):
                ok.append(page)
            else:
                pending.append(page)

        start = self._clock()
        delay = self._retry_delay
        while pending:
            done, pending = self._round(pending)
            ok.extend(done)
            if not pending:
                break
            if self._clock() - start >= self._timeout:
                break
            self._sleep(delay)
            delay = min(delay * 2, MAX_RETRY_DELAY)

        return sorted(ok), sorted(pending)
