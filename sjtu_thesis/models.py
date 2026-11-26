"""Data models shared across modules."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThesisRecord:
    """One thesis as shown in search results and the local library."""

    paperid: str
    title_zh: str
    author: str
    year: str
    degree: str
    department: str = ""
    major: str = ""
    mentor: str = ""
    link_type: str = ""
    title_en: str = ""
    keywords: str = ""
    abstract: str = ""
    has_fulltext: bool = True


@dataclass(frozen=True)
class ReadSession:
    """What the reader page tells us about a readable thesis."""

    fid: str
    store_prefix: str
    page_total: int
    page_width: int
    page_height: int
