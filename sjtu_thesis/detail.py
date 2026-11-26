"""Detail page parsing (``sub2.asp``): metadata plus the Chinese abstract.

Layout quirk worth remembering: the abstract text sits in the cell *before*
the ``摘要：`` label row, and the label row is followed by an empty row. Reading
"the cell after the label" yields nothing.
"""

from __future__ import annotations

import re
from dataclasses import replace

import lxml.html as LH

from .models import ThesisRecord

LABELS = {
    "中文题名": "title_zh",
    "英文题名": "title_en",
    "关键词": "keywords",
    "作者": "author",
    "院系": "department",
    "专业": "major",
    "导师姓名": "mentor",
    "授予学位": "degree",
    "授予年度": "year",
}
ABSTRACT_LABEL = "摘要"
_PAPER_LINK = re.compile(r"paper_link\.asp\?paperid=\d+&(?:amp;)?link_type=([a-z]+)")


def _text(node) -> str:
    return " ".join(node.text_content().split()) if node is not None else ""


def parse_detail(html: str) -> dict:
    """Return the labelled fields plus ``abstract``, ``link_type`` and ``has_fulltext``."""
    data: dict[str, object] = {}
    if not html.strip():
        return data

    tree = LH.fromstring(html)
    rows = tree.xpath("//tr")
    texts_per_row: list[list[str]] = []
    for tr in rows:
        cells = [_text(td) for td in tr.xpath("./td|./th")]
        texts_per_row.append(cells)
        if len(cells) < 2:
            continue
        label = cells[0].rstrip("：:").strip()
        if label in LABELS:
            data[LABELS[label]] = cells[1]

    # The abstract is the long cell immediately before the 摘要 label row.
    for index, cells in enumerate(texts_per_row):
        if cells and cells[0].rstrip("：:").strip() == ABSTRACT_LABEL and index > 0:
            for previous in reversed(texts_per_row[:index]):
                candidate = " ".join(c for c in previous if c).strip()
                if len(candidate) > 40:
                    data["abstract"] = candidate
                    break
            break

    for href in tree.xpath("//a/@href"):
        match = _PAPER_LINK.search(href)
        if match:
            data["link_type"] = match.group(1)
            break

    if "title_zh" in data:
        # A detail page we could parse: no full-text link (or an explicit
        # "论文保密" note) means the thesis is confidential.
        confidential = "论文保密" in " ".join(tree.text_content().split())
        data["has_fulltext"] = bool(data.get("link_type")) and not confidential
    return data


def enrich(rec: ThesisRecord, html: str) -> ThesisRecord:
    """Fill a search-row record with detail-page fields that exist."""
    data = parse_detail(html)
    updates = {
        "title_zh": data.get("title_zh") or rec.title_zh,
        "title_en": data.get("title_en", rec.title_en),
        "keywords": data.get("keywords", rec.keywords),
        "abstract": data.get("abstract", rec.abstract),
        "author": data.get("author") or rec.author,
        "department": data.get("department") or rec.department,
        "major": data.get("major") or rec.major,
        "mentor": data.get("mentor") or rec.mentor,
        "degree": data.get("degree") or rec.degree,
        "year": data.get("year") or rec.year,
        "link_type": data.get("link_type") or rec.link_type,
        "has_fulltext": data.get("has_fulltext", rec.has_fulltext),
    }
    return replace(rec, **updates)
