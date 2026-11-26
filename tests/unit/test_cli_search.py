import json
from pathlib import Path


def test_search_json_output(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import search as search_mod
    from sjtu_thesis.cli.app import main

    html = Path("tests/fixtures/search.html").read_text("utf-8")
    monkeypatch.setattr(
        search_mod,
        "make_client",
        lambda: type("C", (), {"get_html": lambda self, u, **kw: html})(),
    )
    res = CliRunner().invoke(main, ["search", "机器学习", "--json"])
    assert res.exit_code == 0
    data = json.loads(res.stdout)
    assert len(data) == 20 and data[0]["paperid"]


def test_search_save_writes_library(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import search as search_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.store import Store

    html = Path("tests/fixtures/search.html").read_text("utf-8")
    store = Store(tmp_path / "lib.db")
    store.migrate()
    monkeypatch.setattr(
        search_mod,
        "make_client",
        lambda: type("C", (), {"get_html": lambda self, u, **kw: html})(),
    )
    monkeypatch.setattr(search_mod, "open_store", lambda: store)
    res = CliRunner().invoke(main, ["search", "机器学习", "--save"])
    assert res.exit_code == 0
    assert store.stats()["theses"] == 20
    assert store.get_download("163058")["status"] == "embargoed"


def test_info_prints_metadata_from_store(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import info as info_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    s.upsert_thesis(
        ThesisRecord("160315", "量子纠缠态检测", "陆心怡", "2025", "硕士", mentor="张小群")
    )
    monkeypatch.setattr(info_mod, "open_store", lambda: s)
    monkeypatch.setattr(
        info_mod, "make_client", lambda: type("C", (), {"get_html": lambda self, u, **kw: ""})()
    )
    res = CliRunner().invoke(main, ["info", "160315"])
    assert res.exit_code == 0 and "陆心怡" in res.stdout


def test_info_json_uses_detail_abstract(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import info as info_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    s.upsert_thesis(ThesisRecord("1", "题名", "作者", "2025", "硕士"))
    detail = Path("tests/fixtures/detail.html").read_text("utf-8")
    monkeypatch.setattr(info_mod, "open_store", lambda: s)
    monkeypatch.setattr(
        info_mod, "make_client", lambda: type("C", (), {"get_html": lambda self, u, **kw: detail})()
    )
    res = CliRunner().invoke(main, ["info", "1", "--json"])
    assert res.exit_code == 0
    data = json.loads(res.stdout)
    assert data["abstract"].startswith("随着社会")
    assert data["paperid"] == "1"


def test_wide_table_shows_department_and_major(tmp_path, monkeypatch):
    from pathlib import Path

    from typer.testing import CliRunner

    from sjtu_thesis.cli import search as search_mod
    from sjtu_thesis.cli.app import main

    html = Path("tests/fixtures/search.html").read_text("utf-8")
    monkeypatch.setattr(
        search_mod,
        "make_client",
        lambda: type("C", (), {"get_html": lambda self, u, **kw: html})(),
    )
    from rich.console import Console

    monkeypatch.setattr(search_mod, "console", Console(width=200))
    res = CliRunner().invoke(main, ["search", "机器学习", "--wide"])
    assert res.exit_code == 0
    assert "院系" in res.stdout and "专业" in res.stdout
    assert "(036)" in res.stdout  # a department code from the fixture


def test_default_table_stays_compact(tmp_path, monkeypatch):
    from pathlib import Path

    from typer.testing import CliRunner

    from sjtu_thesis.cli import search as search_mod
    from sjtu_thesis.cli.app import main

    html = Path("tests/fixtures/search.html").read_text("utf-8")
    monkeypatch.setattr(
        search_mod,
        "make_client",
        lambda: type("C", (), {"get_html": lambda self, u, **kw: html})(),
    )
    from rich.console import Console

    monkeypatch.setattr(search_mod, "console", Console(width=200))
    res = CliRunner().invoke(main, ["search", "机器学习"])
    assert res.exit_code == 0
    assert "(036)" not in res.stdout


def test_wide_on_narrow_terminal_warns(tmp_path, monkeypatch):
    from pathlib import Path

    from rich.console import Console
    from typer.testing import CliRunner

    from sjtu_thesis.cli import search as search_mod
    from sjtu_thesis.cli.app import main

    html = Path("tests/fixtures/search.html").read_text("utf-8")
    monkeypatch.setattr(
        search_mod,
        "make_client",
        lambda: type("C", (), {"get_html": lambda self, u, **kw: html})(),
    )
    monkeypatch.setattr(search_mod, "console", Console(width=90))
    res = CliRunner().invoke(main, ["search", "机器学习", "--wide"])
    assert res.exit_code == 0
    combined = (res.stdout or "") + (res.stderr or "")
    assert "120" in combined and "--json" in combined
