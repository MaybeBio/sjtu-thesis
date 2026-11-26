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
    """Build an HTTP client from the saved session, or fail asking for login."""
    from ..auth import AuthStore, refresh, state_to_session
    from ..client import Client
    from ..errors import AuthRequired
    from ..paths import session_path

    store = AuthStore(session_path())
    state = store.load()
    if state is None:
        raise AuthRequired("尚未登录，请先运行 `sjtu-thesis login`。")

    def _refresh() -> bool:
        fresh = refresh(state)
        if fresh is None:
            return False
        store.save(fresh)
        return True

    return Client(state_to_session(state), refresh=_refresh)
