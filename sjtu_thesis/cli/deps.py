"""Factories shared by command modules.

Commands import these names into their own module namespace
(`from .deps import make_client, open_store`) so tests can monkeypatch the
command module's attribute instead of reaching into another module.
"""

from __future__ import annotations


def open_store():
    """Open (and migrate) the local library."""
    from ..paths import library_path
    from ..store import Store

    store = Store(library_path())
    store.migrate()
    return store


def make_client():
    """Build an HTTP client from the saved session, or fail asking for login.

    The refresh callback reseats the client's own session: saving the new
    cookies to disk is not enough, because the retry would otherwise repeat
    the request with the expired cookie it was built with.
    """
    from ..auth import AuthStore, refresh, state_to_session
    from ..client import Client
    from ..errors import AuthRequired
    from ..paths import session_path

    store = AuthStore(session_path())
    state = store.load()
    if state is None:
        raise AuthRequired("尚未登录，请先运行 `sjtu-thesis login`。")

    latest = {"state": state}

    client: Client | None = None

    def _refresh() -> bool:
        fresh = refresh(latest["state"])
        if fresh is None:
            return False
        store.save(fresh)
        latest["state"] = fresh
        if client is not None:
            client.set_session(state_to_session(fresh))
        return True

    client = Client(state_to_session(state), refresh=_refresh)
    return client
