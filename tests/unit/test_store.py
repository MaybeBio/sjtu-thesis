import pytest


def test_upsert_is_idempotent_and_keeps_download_state(tmp_path):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    rec = ThesisRecord(paperid="1", title_zh="题名", author="作者", year="2025", degree="硕士")
    s.upsert_thesis(rec)
    s.set_download("1", status="done", pages_total=10)
    s.upsert_thesis(rec)
    assert s.get_download("1")["status"] == "done"
    assert s.stats()["theses"] == 1


def test_by_title_is_exact_after_normalisation(tmp_path):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    s.upsert_thesis(
        ThesisRecord(paperid="1", title_zh="基于 机器学习的 方法", author="A", year="2025", degree="硕士")
    )
    s.upsert_thesis(
        ThesisRecord(paperid="2", title_zh="另一种方法", author="B", year="2025", degree="硕士")
    )
    hits = s.by_title("基于机器学习的方法")
    assert [h.paperid for h in hits] == ["1"]


def test_set_download_rejects_unknown_fields(tmp_path):
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    with pytest.raises(ValueError):
        s.set_download("missing", status="done", nonsense=1)


def test_get_thesis_roundtrips_all_fields(tmp_path):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    rec = ThesisRecord(
        paperid="9",
        title_zh="题名",
        author="作者",
        year="2025",
        degree="博士",
        department="(033)计算机学院",
        mentor="导师",
        keywords="甲，乙",
        abstract="摘要正文" * 20,
        has_fulltext=False,
    )
    s.upsert_thesis(rec)
    assert s.get_thesis("9") == rec


def test_list_downloads_filters_by_status(tmp_path):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    for pid in ("1", "2"):
        s.upsert_thesis(ThesisRecord(paperid=pid, title_zh="T", author="A", year="2025", degree="硕士"))
    s.set_download("1", status="done")
    s.set_download("2", status="failed", last_error="boom")
    assert [d["paperid"] for d in s.list_downloads(status="failed")] == ["2"]
    assert len(s.list_downloads()) == 2
