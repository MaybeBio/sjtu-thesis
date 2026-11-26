"""End-to-end live check: one real thesis, downloaded and verified."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.live


def test_single_thesis_end_to_end(tmp_path):
    from sjtu_thesis.auth import AuthStore, state_to_session
    from sjtu_thesis.client import Client
    from sjtu_thesis.download import DownloadOptions, download_one
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.paths import session_path
    from sjtu_thesis.store import Store

    state = AuthStore(session_path()).load()
    if state is None:
        pytest.skip("no session; run `sjtu-thesis login`")

    store = Store(tmp_path / "lib.db")
    store.migrate()
    rec = ThesisRecord("160315", "基于异常检测算法的量子纠缠态检测", "陆心怡", "2025", "硕士")
    out = download_one(
        Client(state_to_session(state)),
        store,
        rec,
        DownloadOptions(out_dir=tmp_path, page_workers=2, page_timeout=180),
    )
    assert out["status"] == "done", out

    import pymupdf

    with pymupdf.open(out["pdf_path"]) as doc:
        assert doc.page_count == store.get_download("160315")["pages_total"]
        assert len(doc[0].get_pixmap(dpi=40).samples) > 0
        assert doc.metadata["title"] == rec.title_zh
