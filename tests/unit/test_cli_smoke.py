import pytest


def test_help_lists_login():
    from typer.testing import CliRunner

    from sjtu_thesis.cli.app import main

    res = CliRunner().invoke(main, ["--help"])
    assert res.exit_code == 0
    assert "login" in res.stdout


def test_auth_error_maps_to_exit_code_3():
    from sjtu_thesis.cli.app import EXIT_AUTH, handle_errors
    from sjtu_thesis.errors import AuthRequired

    with pytest.raises(SystemExit) as e:
        with handle_errors():
            raise AuthRequired("需要登录")
    assert e.value.code == EXIT_AUTH


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        ("CampusNetworkRequired", 4),
        ("AmbiguousTitle", 2),
        ("ResolveError", 1),
    ],
)
def test_error_types_map_to_exit_codes(exc, code):
    import sjtu_thesis.errors as errors
    from sjtu_thesis.cli.app import handle_errors

    if exc == "AmbiguousTitle":
        error = errors.AmbiguousTitle("多条命中", candidates=[])
    else:
        error = getattr(errors, exc)("失败")
    with pytest.raises(SystemExit) as e:
        with handle_errors():
            raise error
    assert e.value.code == code


def test_login_command_saves_session(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from sjtu_thesis.auth import SessionState
    from sjtu_thesis.cli import login as login_mod
    from sjtu_thesis.cli.app import main

    saved = []

    class FakeStore:
        def __init__(self, path):
            self.path = tmp_path / "session.json"

        def load(self):
            return None

        def save(self, state):
            saved.append(state)

    monkeypatch.setattr(login_mod, "AuthStore", FakeStore)
    monkeypatch.setattr(
        login_mod, "do_login", lambda timeout, on_qr: SessionState(cookies=[{"name": "a"}])
    )
    res = CliRunner().invoke(main, ["login"])
    assert res.exit_code == 0
    assert saved and saved[0].cookies[0]["name"] == "a"
