def _seed(store, paperid="1", title="同名论文"):
    from sjtu_thesis.models import ThesisRecord

    store.upsert_thesis(ThesisRecord(paperid, title, "A", "2025", "硕士"))


def _store(tmp_path):
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    return s


def test_ambiguous_title_exits_2(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import download as dl
    from sjtu_thesis.cli.app import main

    s = _store(tmp_path)
    _seed(s, "1")
    _seed(s, "2")
    monkeypatch.setattr(dl, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["download", "--title", "同名论文"])
    assert res.exit_code == 2
    assert "1" in res.stdout and "2" in res.stdout


def test_unknown_title_exits_1(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import download as dl
    from sjtu_thesis.cli.app import main

    s = _store(tmp_path)
    monkeypatch.setattr(dl, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["download", "--title", "不存在的题名"])
    assert res.exit_code == 1
    assert "未找到" in res.stdout or "未找到" in (res.stderr or "")


def test_unique_title_triggers_download(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import download as dl
    from sjtu_thesis.cli.app import main

    s = _store(tmp_path)
    _seed(s, "7", "唯一题名")
    calls = []
    monkeypatch.setattr(dl, "open_store", lambda: s)
    monkeypatch.setattr(dl, "make_client", lambda: None)
    monkeypatch.setattr(
        dl,
        "download_one",
        lambda client, store, rec, opts: calls.append(rec.paperid)
        or {"paperid": rec.paperid, "status": "done", "pdf_path": "x.pdf", "pages": 3,
            "missing": [], "error": None},
    )
    res = CliRunner().invoke(main, ["download", "--title", "唯一题名", "--out", str(tmp_path)])
    assert res.exit_code == 0
    assert calls == ["7"]


def test_dry_run_does_not_download(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import download as dl
    from sjtu_thesis.cli.app import main

    s = _store(tmp_path)
    _seed(s, "8")
    monkeypatch.setattr(dl, "open_store", lambda: s)
    monkeypatch.setattr(dl, "make_client", lambda: None)
    monkeypatch.setattr(
        dl, "download_one", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not run"))
    )
    res = CliRunner().invoke(main, ["download", "8", "--dry-run"])
    assert res.exit_code == 0
    assert "8" in res.stdout


def test_failed_download_sets_exit_1(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import download as dl
    from sjtu_thesis.cli.app import main

    s = _store(tmp_path)
    _seed(s, "9")
    monkeypatch.setattr(dl, "open_store", lambda: s)
    monkeypatch.setattr(dl, "make_client", lambda: None)
    monkeypatch.setattr(
        dl,
        "download_one",
        lambda client, store, rec, opts: {
            "paperid": rec.paperid, "status": "failed", "pdf_path": None,
            "pages": None, "missing": [1], "error": "缺少 1 页",
        },
    )
    res = CliRunner().invoke(main, ["download", "9", "--out", str(tmp_path)])
    assert res.exit_code == 1
