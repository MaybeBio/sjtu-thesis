"""Filesystem locations and filename rules."""

from __future__ import annotations

import re
from pathlib import Path

from platformdirs import user_config_dir, user_data_dir

from .models import ThesisRecord

APP_NAME = "sjtu-thesis"
_ILLEGAL = re.compile(r'[/\\:*?"<>|\x00-\x1f]')
MAX_NAME_BYTES = 150


def config_dir() -> Path:
    return Path(user_config_dir(APP_NAME))


def data_dir() -> Path:
    return Path(user_data_dir(APP_NAME))


def session_path() -> Path:
    return config_dir() / "session.json"


def library_path() -> Path:
    return data_dir() / "library.db"


def sanitize_filename(name: str, max_bytes: int = MAX_NAME_BYTES) -> str:
    """Drop characters no filesystem accepts and cap the UTF-8 length."""
    cleaned = _ILLEGAL.sub("", name).strip()
    encoded = cleaned.encode("utf-8")
    if len(encoded) <= max_bytes:
        return cleaned
    truncated = encoded[:max_bytes]
    # Never leave a half character behind.
    while truncated:
        try:
            return truncated.decode("utf-8").rstrip()
        except UnicodeDecodeError:
            truncated = truncated[:-1]
    return ""


def pdf_name(rec: ThesisRecord) -> str:
    parts = [rec.year, rec.degree, rec.author, rec.title_zh, rec.paperid]
    return sanitize_filename("_".join(p for p in parts if p)) + ".pdf"


def work_dir(out: Path, paperid: str) -> Path:
    return Path(out) / ".work" / sanitize_filename(paperid, max_bytes=64)
