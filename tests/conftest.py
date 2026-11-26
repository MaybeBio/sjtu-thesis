"""Shared pytest configuration."""

from __future__ import annotations

import os

import pytest


def pytest_collection_modifyitems(config, items):
    """Skip ``live`` tests unless SJTU_LIVE=1 is set."""
    if os.environ.get("SJTU_LIVE") == "1":
        return
    skip_live = pytest.mark.skip(reason="set SJTU_LIVE=1 to run live tests")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)


@pytest.fixture(autouse=True)
def isolate_user_dirs(request, tmp_path, monkeypatch):
    """Point the CLI's real config/data dirs at the test's temp directory.

    A test that forgets to monkeypatch ``open_store`` must never write to the
    developer's actual library. Live tests are exempt: they are meant to use
    the real saved session.
    """
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / ".data"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / ".cache"))
