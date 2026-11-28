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
from .errors import CampusNetworkRequired, ImageNotReady, StorageError
from .models import ReadSession
from .reader import READER_BASE, image_url

MIN_JPEG_BYTES = 5000
MAX_RETRY_DELAY = 10.0
PRIME_URL = READER_BASE + "jumpServlet?page={page}&fid={fid}"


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
        on_page: Callable[[int, int], None] | None = None,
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
        self._on_page = on_page
        self._sleep = sleep
        self._clock = clock

    # -- internals ---------------------------------------------------------
    def _prime(self, page: int) -> None:
        """Ask the viewer to generate this page.

        The server only renders page images when the reader asks for the
        window around a page (that is what its own JS does via jumpServlet).
        Without this, a direct 404 for a page that the web viewer *can* show
        would be retried forever.
        """
        url = PRIME_URL.format(page=page, fid=self._read.fid)
        try:
            self._client.request(
                url,
                referer=self._referer,
                allow_redirects=False,
                extra_headers={"X-Requested-With": "XMLHttpRequest"},
            )
        except Exception:
            # A failed prime is not fatal: the round will report the page as
            # missing and try again.
            pass

    def _fetch(self, page: int) -> tuple[int, bool]:
        url = image_url(self._read.store_prefix, page)
        try:
            data = self._client.get_image(url, self._referer)
        except (ImageNotReady, CampusNetworkRequired):
            raise
        except Exception:
            return page, False
        # A 200 that is not a decodable JPEG must never land on disk and be
        # counted as a page: the PDF would fail later with a generic error.
        if not validate_jpeg(data):
            return page, False
        target = _page_path(self._workdir, page)
        tmp = target.with_suffix(".part")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, target)
        except OSError as exc:
            raise StorageError(f"写入页面文件失败：{exc}") from exc
        return page, True

    def _round(
        self,
        pages: list[int],
        deadline: float | None = None,
        on_success: Callable[[int], None] | None = None,
    ) -> tuple[list[int], list[int]]:
        done: list[int] = []
        failed: list[int] = []
        with ThreadPoolExecutor(max_workers=self._workers) as pool:
            futures = {pool.submit(self._fetch, n): n for n in pages}
            remaining = None
            if deadline is not None:
                remaining = max(0.0, deadline - self._clock())
            try:
                for future in as_completed(futures, timeout=remaining):
                    try:
                        page, ok = future.result()
                    except (CampusNetworkRequired, StorageError):
                        # A blocked campus egress or a full disk will not fix
                        # itself by retrying a page.
                        raise
                    except Exception:
                        page, ok = futures[future], False
                    (done if ok else failed).append(page)
                    if ok and on_success is not None:
                        on_success(page)
            except TimeoutError:
                # The deadline is a wall-clock bound: stop waiting and report
                # whatever has not arrived.
                for future, page in futures.items():
                    if not future.done():
                        future.cancel()
                        failed.append(page)
        return sorted(set(done)), sorted(set(failed))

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
        deadline = start + self._timeout
        finished = set(ok)

        def count(page: int) -> None:
            # Count pages that reached disk, never attempts: retrying a 404
            # must not push the progress bar past the total.
            if page in finished:
                return
            finished.add(page)
            if self._on_page is not None:
                self._on_page(len(finished), total)

        delay = self._retry_delay
        while pending:
            done, pending = self._round(pending, deadline=deadline, on_success=count)
            finished.update(done)
            if not pending:
                break
            if self._clock() >= deadline:
                break
            # Pages the viewer has not touched yet may still be unrendered.
            for page in pending:
                self._prime(page)
            self._sleep(delay)
            delay = min(delay * 2, MAX_RETRY_DELAY)

        return sorted(finished), sorted(pending)
