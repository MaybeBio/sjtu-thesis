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
