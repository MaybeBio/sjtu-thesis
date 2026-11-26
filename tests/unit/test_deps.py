"""``deps.make_client`` must make a silent refresh actually take effect."""

from __future__ import annotations


class FakeResp:
    def __init__(self, url, body=b"", history=()):
        self.status_code = 200
        self.url = url
        self.content = body
        self.history = list(history)
        self.headers: dict = {}


class FakeSession:
    """Stands in for requests.Session, remembering which cookie each call used."""

    def __init__(self, cookies):
        self.cookies = dict(cookies)
        self.seen: list[str] = []
        self.trust_env = True

    def get(self, url, **kwargs):
        self.seen.append(self.cookies.get("JSESSIONID", ""))
        if self.cookies.get("JSESSIONID") == "old":
            return FakeResp("https://jaccount.sjtu.edu.cn/jaccount/jalogin")
        return FakeResp(url, "<html><table></table>共 3 条记录</html>".encode())


def _state(value: str):
    from sjtu_thesis.auth import SessionState

    return SessionState(
        cookies=[
            {
                "name": "JSESSIONID",
                "value": value,
                "domain": "thesis.lib.sjtu.edu.cn",
                "path": "/",
            }
        ],
        saved_at="2026-11-26T00:00:00",
    )


def test_refresh_reseats_the_session_used_by_the_retry(monkeypatch):
    from sjtu_thesis import auth
    from sjtu_thesis.cli import deps

    sessions: list[FakeSession] = []
    saved: list = []

    class FakeStore:
        def __init__(self, path):
            pass

        def load(self):
            return _state("old")

        def save(self, state):
            saved.append(state)

    def fake_state_to_session(state):
        session = FakeSession({c["name"]: c["value"] for c in state.cookies})
        sessions.append(session)
        return session

    monkeypatch.setattr(auth, "AuthStore", FakeStore)
    monkeypatch.setattr(auth, "state_to_session", fake_state_to_session)
    monkeypatch.setattr(auth, "refresh", lambda state, timeout=60.0: _state("new"))

    client = deps.make_client()
    html = client.get_html(
        "http://thesis.lib.sjtu.edu.cn/sub.asp?page=1", expect_table=True
    )

    assert "条记录" in html
    assert saved and saved[0].cookies[0]["value"] == "new"
    assert len(sessions) == 2, "the refreshed cookies need their own session"
    assert sessions[1].seen == ["new"], "the retry must use the refreshed cookie"


def test_refresh_uses_the_latest_state_on_a_second_expiry(monkeypatch):
    from sjtu_thesis import auth
    from sjtu_thesis.cli import deps

    calls: list[str] = []

    class FakeStore:
        def __init__(self, path):
            pass

        def load(self):
            return _state("old")

        def save(self, state):
            pass

    def fake_state_to_session(state):
        return FakeSession({c["name"]: c["value"] for c in state.cookies})

    def fake_refresh(state, timeout=60.0):
        calls.append(state.cookies[0]["value"])
        return _state("new" if len(calls) == 1 else "newer")

    monkeypatch.setattr(auth, "AuthStore", FakeStore)
    monkeypatch.setattr(auth, "state_to_session", fake_state_to_session)
    monkeypatch.setattr(auth, "refresh", fake_refresh)

    client = deps.make_client()
    client.refresh_session()
    client.refresh_session()

    assert calls == ["old", "new"]
