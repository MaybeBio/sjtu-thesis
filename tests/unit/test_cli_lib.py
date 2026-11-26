import hashlib


def _store(tmp_path):
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    return s


def _pdf(path, pages=2):
    import pymupdf

    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page()
    doc.save(path)
    doc.close()
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_verify_flags_incomplete_pdf(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord

    s = _store(tmp_path)
    s.upsert_thesis(ThesisRecord("1", "T", "A", "2025", "硕士"))
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.7")
    s.set_download(
        "1", status="done", pdf_path=str(pdf), pages_total=5, incomplete=1, missing_pages="[3]"
    )
    monkeypatch.setattr(lib_mod, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["lib", "verify"])
    assert res.exit_code == 1
    assert "1" in res.stdout and "缺页" in res.stdout


def test_verify_accepts_good_pdf_and_detects_hash_mismatch(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord

    s = _store(tmp_path)
    good = tmp_path / "good.pdf"
    digest = _pdf(good, pages=2)
    s.upsert_thesis(ThesisRecord("10", "好文件", "A", "2025", "硕士"))
    s.set_download("10", status="done", pdf_path=str(good), pages_total=2, sha256=digest)

    bad = tmp_path / "bad.pdf"
    _pdf(bad, pages=1)
    s.upsert_thesis(ThesisRecord("11", "被改过", "B", "2025", "硕士"))
    s.set_download("11", status="done", pdf_path=str(bad), pages_total=2, sha256="deadbeef")

    monkeypatch.setattr(lib_mod, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["lib", "verify"])
    assert res.exit_code == 1
    assert "11" in res.stdout
    assert "好文件" not in res.stdout


def test_verify_fix_resets_broken_to_pending(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord

    s = _store(tmp_path)
    s.upsert_thesis(ThesisRecord("12", "坏", "A", "2025", "硕士"))
    s.set_download("12", status="done", pdf_path=str(tmp_path / "missing.pdf"), pages_total=3)
    monkeypatch.setattr(lib_mod, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["lib", "verify", "--fix"])
    assert res.exit_code == 1
    assert s.get_download("12")["status"] == "pending"


def test_lib_search_finds_short_term(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord

    s = _store(tmp_path)
    s.upsert_thesis(ThesisRecord("20", "量子纠缠态检测", "陆心怡", "2025", "硕士"))
    monkeypatch.setattr(lib_mod, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["lib", "search", "量子"])
    assert res.exit_code == 0
    assert "量子纠缠态检测" in res.stdout


def test_lib_stats_and_list(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord

    s = _store(tmp_path)
    s.upsert_thesis(ThesisRecord("30", "T", "A", "2025", "硕士"))
    s.set_download("30", status="done", pdf_path="/tmp/x.pdf", bytes=1234)
    monkeypatch.setattr(lib_mod, "open_store", lambda: s)

    res = CliRunner().invoke(main, ["lib", "stats"])
    assert res.exit_code == 0
    assert "1" in res.stdout

    res = CliRunner().invoke(main, ["lib", "list", "--status", "done"])
    assert res.exit_code == 0
    assert "30" in res.stdout
