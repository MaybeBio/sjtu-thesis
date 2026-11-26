"""Batch metadata harvesting."""

from __future__ import annotations

from collections.abc import Callable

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
    stats = {"scanned": 0, "saved": 0, "embargoed": 0, "pages": 0}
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
            if on_progress is not None:
                on_progress(stats["scanned"], record)

        page += 1
        if all_pages:
            if page > last_page:
                break
        elif page > (max_pages or 1):
            break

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
