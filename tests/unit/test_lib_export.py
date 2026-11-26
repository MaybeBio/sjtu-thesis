import json


def _seed(tmp_path):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store

    s = Store(tmp_path / "lib.db")
    s.migrate()
    s.upsert_thesis(ThesisRecord("1", "题名", "作者", "2025", "硕士", mentor="导师"))
    s.upsert_thesis(ThesisRecord("2", "博士题名", "作者乙", "2024", "博士"))
    return s


def test_export_csv_has_header_and_row(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main

    monkeypatch.setattr(lib_mod, "open_store", lambda: _seed(tmp_path))
    res = CliRunner().invoke(main, ["lib", "export", "--format", "csv"])
    assert res.exit_code == 0
    lines = res.stdout.strip().splitlines()
    assert lines[0].startswith("paperid,") and "导师" in lines[0]
    assert any("题名" in line and "作者" in line for line in lines[1:])


def test_export_bibtex_uses_degree(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main

    monkeypatch.setattr(lib_mod, "open_store", lambda: _seed(tmp_path))
    res = CliRunner().invoke(main, ["lib", "export", "--format", "bibtex"])
    assert "@mastersthesis{sjtu1" in res.stdout
    assert "@phdthesis{sjtu2" in res.stdout
    assert "Shanghai Jiao Tong University" in res.stdout


def test_export_json(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main

    monkeypatch.setattr(lib_mod, "open_store", lambda: _seed(tmp_path))
    res = CliRunner().invoke(main, ["lib", "export", "--format", "json"])
    assert res.exit_code == 0
    data = json.loads(res.stdout)
    assert len(data) == 2 and data[0]["paperid"] in {"1", "2"}


def test_export_to_file(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main

    monkeypatch.setattr(lib_mod, "open_store", lambda: _seed(tmp_path))
    target = tmp_path / "out.csv"
    res = CliRunner().invoke(main, ["lib", "export", "--format", "csv", "--out", str(target)])
    assert res.exit_code == 0
    assert target.exists()
    assert target.read_text(encoding="utf-8-sig").startswith("paperid,")
