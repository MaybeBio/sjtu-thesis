"""Live authentication checks (need a real session and campus network)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.live


def test_refresh_with_saved_state_returns_usable_state_or_none():
    from sjtu_thesis.auth import AuthStore, refresh
    from sjtu_thesis.paths import session_path

    state = AuthStore(session_path()).load()
    if state is None:
        pytest.skip("no saved session")
    fresh = refresh(state)
    assert fresh is None or fresh.cookies


def test_saved_session_can_fetch_search_results():
    from sjtu_thesis.auth import AuthStore, state_to_session
    from sjtu_thesis.client import Client, is_empty_result
    from sjtu_thesis.paths import session_path

    state = AuthStore(session_path()).load()
    if state is None:
        pytest.skip("no saved session")
    client = Client(state_to_session(state))
    url = (
        "http://thesis.lib.sjtu.edu.cn/sub.asp?"
        "content=%E6%9C%BA%E5%99%A8%E5%AD%A6%E4%B9%A0&choose_key=topic&xuewei=0&px=2&page=1"
    )
    html = client.get_html(url, expect_table=True)
    assert "<table" in html.lower() or is_empty_result(html)
