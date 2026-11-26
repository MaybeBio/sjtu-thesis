"""The store must be usable from the worker threads the downloader spawns."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor


def _store(tmp_path):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    store = Store(tmp_path / "lib.db")
    store.migrate()
    for pid in ("1", "2", "3"):
        store.upsert_thesis(ThesisRecord(pid, "T", "A", "2025", "硕士"))
    return store


def test_store_is_usable_from_worker_threads(tmp_path):
    store = _store(tmp_path)
    errors: list[BaseException] = []

    def work(pid: str) -> None:
        try:
            store.get_thesis(pid)
            store.set_download(pid, status="pending")
        except BaseException as exc:  # noqa: BLE001 - the point is to catch anything
            errors.append(exc)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(work, ["1", "2", "3"]))

    assert errors == []
    assert store.get_download("1")["status"] == "pending"


def test_run_queue_with_real_store_and_two_workers(tmp_path):
    from sjtu_thesis import batch
    from sjtu_thesis.download import DownloadOptions

    store = _store(tmp_path)
    for pid in ("1", "2", "3"):
        store.set_download(pid, status="pending")

    stats = batch.run_queue(
        client=None,
        store=store,
        opts=DownloadOptions(out_dir=tmp_path, jobs=2),
        fake_download=lambda rec: {"paperid": rec.paperid, "status": "done"},
    )
    assert stats["done"] == 3
    assert stats["failed"] == 0
