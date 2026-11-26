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
