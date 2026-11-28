from pathlib import Path

import pytest


def _make_jpeg() -> bytes:
    """A real, decodable JPEG — page bytes must survive validation."""
    import io
    import random

    from PIL import Image

    rng = random.Random(0)
    image = Image.new("RGB", (120, 170))
    image.putdata(
        [(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(120 * 170)]
    )
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=95)
    return buffer.getvalue()


# Built at import time: lazily initialising PIL's encoders inside a worker
# thread deadlocks against pytest's import machinery.
JPEG = _make_jpeg()


def _jpeg() -> bytes:
    return JPEG


class StubClient:
    """第 1 轮只给 3 页，第 2 轮给到 5 页，之后全给。"""

    def __init__(self, rounds=(3, 5, 99)):
        self.rounds = list(rounds)
        self.round = 0

    def get_image(self, url, referer):
        from sjtu_thesis.errors import ImageNotReady

        page = int(url.rsplit("_", 1)[1].split(".")[0])
        ready = max(self.rounds[min(self.round, len(self.rounds) - 1)], 0)
        if page > ready:
            raise ImageNotReady(str(page))
        return _jpeg()


def test_ensure_all_polls_until_ready(tmp_path):
    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    rs = ReadSession(fid="f", store_prefix="p", page_total=8, page_width=1000, page_height=1414)
    stub = StubClient()
    calls = {"n": 0}

    def fake_sleep(_):
        calls["n"] += 1
        stub.round += 1

    pf = PageFetcher(stub, rs, tmp_path, workers=1, sleep=fake_sleep)
    ok, missing = pf.ensure_all()
    assert missing == []
    assert ok == [1, 2, 3, 4, 5, 6, 7, 8]
    assert calls["n"] >= 1
    assert (tmp_path / "P01_00008.jpg").exists()


def test_ensure_all_times_out_and_reports_missing(tmp_path):
    from sjtu_thesis.errors import ImageNotReady
    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    class Never:
        def get_image(self, url, referer):
            raise ImageNotReady("no")

    rs = ReadSession(fid="f", store_prefix="p", page_total=3, page_width=1000, page_height=1414)
    times = iter([0, 1, 2, 9999])
    pf = PageFetcher(
        Never(),
        rs,
        tmp_path,
        workers=1,
        timeout=10,
        sleep=lambda _: None,
        clock=lambda: next(times, 9999),
    )
    ok, missing = pf.ensure_all()
    assert ok == []
    assert missing == [1, 2, 3]


def test_ensure_all_skips_valid_cached_pages(tmp_path, monkeypatch):
    import random

    from PIL import Image

    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    rng = random.Random(0)
    noise = Image.new("RGB", (200, 280))
    noise.putdata([(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(200 * 280)])
    noise.save(tmp_path / "P01_00001.jpg", "JPEG", quality=95)
    calls = []

    class Recording:
        def get_image(self, url, referer):
            calls.append(url)
            return _jpeg()

    rs = ReadSession(fid="f", store_prefix="p", page_total=1, page_width=200, page_height=280)
    ok, missing = PageFetcher(Recording(), rs, tmp_path).ensure_all()
    assert ok == [1] and missing == []
    assert calls == []  # the cached page was reused


def test_validate_jpeg_rejects_stub_and_truncation():
    from sjtu_thesis.images import validate_jpeg

    assert validate_jpeg(b"\xff\xd8" + b"\x00" * 6000) is False
    assert validate_jpeg("<html>不能打开</html>".encode()) is False


def test_undecodable_page_is_not_counted_as_ok(tmp_path):
    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    class Broken:
        """Looks like a JPEG by magic bytes, but PIL cannot decode it."""

        def get_image(self, url, referer):
            return b"\xff\xd8" + b"\x00" * 6000

    rs = ReadSession(fid="f", store_prefix="p", page_total=2, page_width=100, page_height=140)
    times = iter([0, 9999])
    ok, missing = PageFetcher(
        Broken(), rs, tmp_path, workers=1, timeout=5, sleep=lambda _: None,
        clock=lambda: next(times, 9999),
    ).ensure_all()
    assert ok == []
    assert missing == [1, 2]


def test_storage_failure_is_fatal_not_missing(tmp_path, monkeypatch):
    from sjtu_thesis.errors import StorageError
    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    class Ok:
        def get_image(self, url, referer):
            return JPEG

    def boom(self, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", boom)
    rs = ReadSession(fid="f", store_prefix="p", page_total=1, page_width=100, page_height=140)
    with pytest.raises(StorageError):
        PageFetcher(Ok(), rs, tmp_path, workers=1, timeout=0, sleep=lambda _: None).ensure_all()


def test_page_timeout_is_a_wall_clock_bound(tmp_path):
    import time

    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    class Slow:
        def get_image(self, url, referer):
            time.sleep(0.4)
            return JPEG

    rs = ReadSession(fid="f", store_prefix="p", page_total=10, page_width=100, page_height=140)
    started = time.monotonic()
    ok, missing = PageFetcher(Slow(), rs, tmp_path, workers=1, timeout=0.5).ensure_all()
    elapsed = time.monotonic() - started
    assert elapsed < 3.0, f"timeout was not enforced (took {elapsed:.1f}s)"
    assert missing, "unfinished pages must be reported"


def test_on_page_progress_callback_reports_each_page(tmp_path):
    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    class Ok:
        def get_image(self, url, referer):
            return JPEG

    seen = []
    rs = ReadSession(fid="f", store_prefix="p", page_total=3, page_width=100, page_height=140)
    PageFetcher(Ok(), rs, tmp_path, workers=1, on_page=lambda done, total: seen.append((done, total))).ensure_all()
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_progress_counts_successes_not_attempts(tmp_path):
    """Retrying 失败的页不能把进度条撑过总页数。"""
    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    class Rounds(StubClient):
        pass

    rs = ReadSession(fid="f", store_prefix="p", page_total=8, page_width=1000, page_height=1400)
    stub = Rounds(rounds=(3, 5, 99))
    seen: list[tuple[int, int]] = []

    def bump(rounds_seen):
        stub.round += 1
        rounds_seen.append(1)

    seen_rounds: list[int] = []
    pf = PageFetcher(
        stub,
        rs,
        tmp_path,
        workers=1,
        sleep=lambda _: bump(seen_rounds),
        on_page=lambda done, total: seen.append((done, total)),
    )
    ok, missing = pf.ensure_all()
    assert missing == []
    assert [d for d, _ in seen] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert max(d for d, _ in seen) <= 8
    assert all(t == 8 for _, t in seen)


def test_missing_pages_are_primed_through_the_viewer(tmp_path):
    """服务端只在阅读器请求某个页时生成图片；直连 404 时要先触发。"""
    from sjtu_thesis.errors import ImageNotReady
    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    class Priming:
        def __init__(self):
            self.primed: list[str] = []
            self.ready = False

        def request(self, url, **kwargs):
            if "jumpServlet" in url:
                self.primed.append(url)
                self.ready = True
            return type("R", (), {"status_code": 200, "headers": {}, "content": b"{}"})()

        def get_image(self, url, referer):
            if not self.ready:
                raise ImageNotReady("not generated")
            return JPEG

    client = Priming()
    rs = ReadSession(fid="FID123", store_prefix="p", page_total=3, page_width=100, page_height=140)
    ok, missing = PageFetcher(
        client, rs, tmp_path, workers=1, timeout=5, sleep=lambda _: None
    ).ensure_all()
    assert ok == [1, 2, 3] and missing == []
    assert any("jumpServlet?page=1" in u for u in client.primed)
    assert any("jumpServlet?page=3" in u for u in client.primed)
    assert all("fid=FID123" in u for u in client.primed)


def test_cached_pages_are_not_primed(tmp_path):
    from PIL import Image, ImageDraw

    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession

    image = Image.new("RGB", (120, 170), "white")
    ImageDraw.Draw(image).text((10, 10), "x", fill="black")
    image.save(tmp_path / "P01_00001.jpg", "JPEG", quality=95)

    class NoPrime:
        def request(self, url, **kwargs):
            raise AssertionError("已完成页不应触发 jumpServlet")

        def get_image(self, url, referer):
            return JPEG

    rs = ReadSession(fid="f", store_prefix="p", page_total=1, page_width=100, page_height=140)
    ok, missing = PageFetcher(NoPrime(), rs, tmp_path).ensure_all()
    assert ok == [1] and missing == []
