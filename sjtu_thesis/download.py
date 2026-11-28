"""Single-thesis download orchestration and its persisted state machine."""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .assemble import build_pdf
from .detail import parse_detail
from .errors import (
    AuthRequired,
    CampusNetworkRequired,
    IncompleteThesis,
    ResolveError,
    StorageError,
)
from .images import PageFetcher
from .models import ThesisRecord
from .paths import pdf_name, work_dir
from .reader import open_reader, resolve_fid
from .store import Store

DETAIL_URL = "http://thesis.lib.sjtu.edu.cn/sub2.asp?paperid={paperid}"


@dataclass
class DownloadOptions:
    out_dir: Path
    jobs: int = 2
    page_workers: int = 2
    page_timeout: float = 120.0
    force: bool = False
    keep_images: bool = False
    allow_placeholders: bool = False
    on_page: Callable[[str, int, int], None] | None = None


def _result(rec: ThesisRecord, status: str, **extra) -> dict:
    payload: dict = {
        "paperid": rec.paperid,
        "status": status,
        "pdf_path": None,
        "pages": None,
        "missing": [],
        "error": None,
    }
    payload.update(extra)
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _prune_empty_parent(work: Path) -> None:
    """Drop ``.work/`` once the last thesis inside it is gone."""
    parent = Path(work).parent
    try:
        parent.rmdir()
    except OSError:
        pass


def _detail_data(client, rec: ThesisRecord) -> dict:
    """Fetch the detail page only when we still need something from it."""
    if rec.link_type and rec.has_fulltext:
        return {}
    html = client.get_html(DETAIL_URL.format(paperid=rec.paperid), expect_table=True)
    return parse_detail(html)


def download_one(client, store: Store, rec: ThesisRecord, opts: DownloadOptions) -> dict:
    """Resolve, fetch every page, assemble the PDF and record the outcome.

    Network failures that affect everything (expired session, no campus
    network) propagate; per-thesis problems are recorded and returned.
    """
    store.upsert_thesis(rec)
    existing = store.get_download(rec.paperid) or {}

    if not rec.has_fulltext:
        store.set_download(rec.paperid, status="embargoed", last_error="论文保密，无正文")
        return _result(rec, "embargoed")

    if not opts.force and existing.get("status") == "done":
        pdf_path = existing.get("pdf_path")
        if pdf_path and Path(pdf_path).exists():
            return _result(rec, "done", pdf_path=pdf_path, pages=existing.get("pages_total"))

    work = work_dir(opts.out_dir, rec.paperid)
    attempts = int(existing.get("attempts") or 0) + 1
    try:
        store.set_download(rec.paperid, status="resolving", attempts=attempts, last_error=None)
        detail = _detail_data(client, rec)
        if detail.get("has_fulltext") is False:
            store.set_download(
                rec.paperid, status="embargoed", last_error="论文保密，无正文"
            )
            return _result(rec, "embargoed")
        link_type = detail.get("link_type") or rec.link_type or "yanjiu"
        fid = resolve_fid(client, rec.paperid, link_type)
        store.set_download(rec.paperid, status="downloading", fid=fid)

        read = open_reader(client, fid)
        store.set_download(
            rec.paperid,
            pages_total=read.page_total,
            store_prefix=read.store_prefix,
            pages_done=0,
        )

        progress = None
        if opts.on_page is not None:
            reporter = opts.on_page
            progress = lambda done, total: reporter(rec.paperid, done, total)  # noqa: E731

        ok, missing = PageFetcher(
            client,
            read,
            work,
            workers=opts.page_workers,
            timeout=opts.page_timeout,
            on_page=progress,
        ).ensure_all()
        store.set_download(rec.paperid, pages_done=len(ok), missing_pages=missing)

        if missing and not opts.allow_placeholders:
            raise IncompleteThesis(
                f"缺少 {len(missing)} 页正文（{', '.join(map(str, missing[:20]))}），未生成 PDF。"
                "这些页在网页阅读器中同样打不开：服务端未能把源 PDF 转成页面图片，"
                "常见于源文件损坏。"
                "可加 --allow-placeholders 生成带占位页的版本，或稍后重试。",
                missing=missing,
            )

        store.set_download(rec.paperid, status="assembling")
        out_path = Path(opts.out_dir) / pdf_name(rec)
        meta = {
            "title": rec.title_zh,
            "author": rec.author,
            "subject": " ".join(p for p in (rec.year, rec.degree, rec.department) if p),
            "keywords": rec.mentor,
        }
        built = build_pdf(
            work,
            out_path,
            read=read,
            meta=meta,
            allow_placeholders=opts.allow_placeholders,
        )

        store.set_download(
            rec.paperid,
            status="done",
            pdf_path=str(built.path),
            sha256=_sha256(built.path),
            bytes=built.bytes,
            pages_total=built.pages,
            missing_pages=built.missing or None,
            incomplete=int(bool(built.missing)),
            last_error=None,
        )
        if not opts.keep_images:
            shutil.rmtree(work, ignore_errors=True)
            _prune_empty_parent(work)
        return _result(
            rec,
            "done",
            pdf_path=str(built.path),
            pages=built.pages,
            missing=built.missing,
        )
    except (AuthRequired, CampusNetworkRequired, StorageError):
        store.set_download(rec.paperid, status="failed", last_error="网络或登录状态异常")
        raise
    except IncompleteThesis as exc:
        store.set_download(rec.paperid, status="failed", last_error=str(exc))
        return _result(rec, "failed", missing=exc.missing, error=str(exc))
    except ResolveError as exc:
        store.set_download(rec.paperid, status="failed", last_error=str(exc))
        return _result(rec, "failed", error=str(exc))
    except Exception as exc:  # noqa: BLE001 - recorded, never swallowed silently
        store.set_download(rec.paperid, status="failed", last_error=f"{type(exc).__name__}: {exc}")
        return _result(rec, "failed", error=f"{type(exc).__name__}: {exc}")
