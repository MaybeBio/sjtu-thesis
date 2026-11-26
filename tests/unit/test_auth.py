def test_qr_ascii_roundtrip_from_fixture():
    from pathlib import Path

    from sjtu_thesis.auth import qr_ascii

    art = qr_ascii(Path("tests/fixtures/qr.png").read_bytes())
    assert "█" in art or "▀" in art
    rows = [r for r in art.splitlines() if r.strip()]
    assert len(rows) >= 10


def test_session_state_roundtrip_and_permissions(tmp_path):
    from sjtu_thesis.auth import AuthStore, SessionState

    store = AuthStore(tmp_path / "session.json")
    store.save(
        SessionState(
            cookies=[{"name": "a", "value": "b", "domain": ".sjtu.edu.cn"}],
            saved_at="2026-11-26T00:00:00",
        )
    )
    assert store.load().cookies[0]["name"] == "a"
    assert (tmp_path / "session.json").stat().st_mode & 0o777 == 0o600


def test_storage_state_converts_to_session_state():
    from sjtu_thesis.auth import session_state_from_storage

    raw = {
        "cookies": [
            {
                "name": "JSESSIONID",
                "value": "x",
                "domain": "thesis.lib.sjtu.edu.cn",
                "path": "/",
                "expires": -1,
            }
        ],
        "origins": [],
    }
    state = session_state_from_storage(raw)
    assert state.cookies[0]["name"] == "JSESSIONID"
    assert state.source == "qr"
    assert state.saved_at


def test_storage_state_for_browser_roundtrips_cookies():
    from sjtu_thesis.auth import SessionState, storage_state_for_browser

    state = SessionState(cookies=[{"name": "a", "value": "b", "domain": ".sjtu.edu.cn"}])
    raw = storage_state_for_browser(state)
    assert raw["cookies"][0]["name"] == "a"
    assert raw["origins"] == []
