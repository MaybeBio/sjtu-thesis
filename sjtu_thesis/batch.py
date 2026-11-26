"""Batch metadata harvesting."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from .detail import enrich
from .errors import AuthRequired, CampusNetworkRequired, SjtuThesisError
from .models import ThesisRecord
from .search import build_url, parse_last_page, parse_results
from .store import Store

DETAIL_URL = "http://thesis.lib.sjtu.edu.cn/sub2.asp?paperid={paperid}"
MAX_PAGES_SAFETY = 500


def harvest(
    client,
    store: Store,
    query: str,
    *,
    by: str = "topic",
    degree: str = "both",
    sort: str = "year",
    max_pages: int | None = 1,
    all_pages: bool = False,
    with_detail: bool = True,
    dry_run: bool = False,
    on_progress: Callable[[int, ThesisRecord], None] | None = None,
) -> dict:
    """Walk the result pages and store every row; returns a small summary."""
    stats = {"scanned": 0, "saved": 0, "embargoed": 0, "pages": 0, "truncated": False}
    page = 1
    last_page = 1

    while page <= MAX_PAGES_SAFETY:
        html = client.get_html(
            build_url(query, by=by, degree=degree, sort=sort, page=page), expect_table=True
        )
        records = parse_results(html)
        if not records:
            break
        stats["pages"] += 1
        last_page = parse_last_page(html)

        for record in records:
            stats["scanned"] += 1
            if with_detail and record.has_fulltext and not dry_run:
                record = _with_detail(client, record)
            if not dry_run:
                store.upsert_thesis(record)
            stats["saved"] += 1
            if not record.has_fulltext:
                stats["embargoed"] += 1
                if not dry_run:
                    store.set_download(
                        record.paperid, status="embargoed", last_error="论文保密，无正文"
                    )
            elif not dry_run:
                store.ensure_download(record.paperid, status="pending")
            if on_progress is not None:
                on_progress(stats["scanned"], record)

        page += 1
        if all_pages:
            if page > last_page:
                break
        elif page > (max_pages or 1):
            break

    if all_pages and last_page > stats["pages"]:
        # The safety guard stopped us short: say so rather than pretend the
        # library is complete.
        stats["truncated"] = True

    return stats


def _with_detail(client, record: ThesisRecord) -> ThesisRecord:
    """A failed detail fetch must not lose the row we already have."""
    try:
        html = client.get_html(DETAIL_URL.format(paperid=record.paperid), expect_table=True)
    except (AuthRequired, CampusNetworkRequired):
        raise
    except SjtuThesisError:
        return record
    except Exception:
        return record
    return enrich(record, html)


def retry_failed(store: Store, status: str = "failed") -> int:
    """Move failed downloads back to the queue; returns how many moved."""
    moved = 0
    for row in store.list_downloads(status=status, limit=100000):
        paperid = row["paperid"]
        store.set_download(paperid, status="pending")
        moved += 1
    return moved


def run_queue(
    client,
    store: Store,
    *,
    opts,
    limit: int | None = None,
    status: str = "pending",
    on_result: Callable[[dict], None] | None = None,
    fake_download: Callable[[ThesisRecord], dict] | None = None,
) -> dict:
    """Download everything in the queue, one thesis per worker."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    rows = store.list_downloads(status=status, limit=limit or 100000)
    stats = {"done": 0, "failed": 0, "skipped": 0, "embargoed": 0, "total": len(rows)}

    jobs = max(1, int(getattr(opts, "jobs", 1) or 1))

    def work(row: dict) -> dict:
        record = store.get_thesis(row["paperid"]) or ThesisRecord(
            paperid=row["paperid"],
            title_zh=row.get("title_zh") or "",
            author="",
            year="",
            degree="",
        )
        if fake_download is not None:
            return fake_download(record)
        from .download import DownloadOptions, download_one

        options = (
            opts
            if isinstance(opts, DownloadOptions)
            else DownloadOptions(out_dir=Path("theses"))
        )
        return download_one(client, store, record, options)

    def record_result(result: dict) -> None:
        outcome = result.get("status", "failed")
        key = outcome if outcome in stats else "failed"
        stats[key] += 1
        if on_result is not None:
            on_result(result)

    if jobs <= 1 or len(rows) <= 1:
        for row in rows:
            record_result(work(row))
        return stats

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(work, row) for row in rows]
        for future in as_completed(futures):
            record_result(future.result())
    return stats
