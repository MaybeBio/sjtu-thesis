def _store(tmp_path):
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    return s


def _seed(store, paperid, status=None):
    from sjtu_thesis.models import ThesisRecord

    store.upsert_thesis(ThesisRecord(paperid, "T", "A", "2025", "硕士"))
    if status:
        store.set_download(paperid, status=status)


def test_retry_resets_failed_to_pending(tmp_path):
    from sjtu_thesis.batch import retry_failed

    s = _store(tmp_path)
    _seed(s, "1", "failed")
    assert retry_failed(s) == 1
    assert s.get_download("1")["status"] == "pending"


def test_retry_ignores_other_statuses(tmp_path):
    from sjtu_thesis.batch import retry_failed

    s = _store(tmp_path)
    _seed(s, "1", "done")
    _seed(s, "2", "failed")
    assert retry_failed(s) == 1
    assert s.get_download("1")["status"] == "done"


def test_queue_runs_only_pending(tmp_path):
    from sjtu_thesis import batch

    s = _store(tmp_path)
    _seed(s, "1", "done")
    _seed(s, "2", "pending")
    seen = []
    stats = batch.run_queue(
        client=None,
        store=s,
        opts=None,
        on_result=lambda r: seen.append(r["paperid"]),
        fake_download=lambda rec: {"paperid": rec.paperid, "status": "done"},
    )
    assert seen == ["2"]
    assert stats["done"] == 1
    assert stats["failed"] == 0


def test_queue_counts_failures(tmp_path):
    from sjtu_thesis import batch

    s = _store(tmp_path)
    _seed(s, "3", "pending")
    stats = batch.run_queue(
        client=None,
        store=s,
        opts=None,
        fake_download=lambda rec: {
            "paperid": rec.paperid, "status": "failed", "missing": [1], "error": "x"
        },
    )
    assert stats["failed"] == 1


def test_queue_respects_limit(tmp_path):
    from sjtu_thesis import batch

    s = _store(tmp_path)
    for pid in ("1", "2", "3"):
        _seed(s, pid, "pending")
    seen = []
    batch.run_queue(
        client=None,
        store=s,
        opts=None,
        limit=2,
        on_result=lambda r: seen.append(r["paperid"]),
        fake_download=lambda rec: {"paperid": rec.paperid, "status": "done"},
    )
    assert len(seen) == 2


def test_cli_batch_retry_reports_count(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import batch as batch_cli
    from sjtu_thesis.cli.app import main

    s = _store(tmp_path)
    _seed(s, "1", "failed")
    _seed(s, "2", "failed")
    monkeypatch.setattr(batch_cli, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["batch", "retry"])
    assert res.exit_code == 0
    assert "2" in res.stdout
    assert s.get_download("1")["status"] == "pending"


def test_cli_batch_download_dry_run_lists_queue(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import batch as batch_cli
    from sjtu_thesis.cli.app import main

    s = _store(tmp_path)
    _seed(s, "1", "pending")
    _seed(s, "2", "done")
    monkeypatch.setattr(batch_cli, "open_store", lambda: s)
    monkeypatch.setattr(batch_cli, "make_client", lambda: None)
    res = CliRunner().invoke(main, ["batch", "download", "--dry-run"])
    assert res.exit_code == 0
    assert "1 篇" in res.stdout


def test_cli_batch_download_ids_file_enqueues(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import batch as batch_cli
    from sjtu_thesis.cli.app import main

    s = _store(tmp_path)
    ids = tmp_path / "ids.txt"
    ids.write_text("42\n43\n", encoding="utf-8")
    seen = []
    monkeypatch.setattr(batch_cli, "open_store", lambda: s)
    monkeypatch.setattr(batch_cli, "make_client", lambda: None)
    monkeypatch.setattr(
        batch_cli,
        "run_queue",
        lambda client, store, **kw: seen.append(
            [r["paperid"] for r in store.list_downloads(status="pending")]
        )
        or {"done": 2, "failed": 0, "skipped": 0, "embargoed": 0, "total": 2},
    )
    res = CliRunner().invoke(main, ["batch", "download", "--ids-file", str(ids)])
    assert res.exit_code == 0
    assert seen and set(seen[0]) == {"42", "43"}
