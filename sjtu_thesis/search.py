"""Search page URL construction and result parsing."""

from __future__ import annotations

import re
from urllib.parse import quote

import lxml.html as LH

from .models import ThesisRecord

SEARCH_BASE = "http://thesis.lib.sjtu.edu.cn/sub.asp"

# CLI name -> site token. Note 导师 is `teacher`: `mentor` returns zero rows.
FIELDS: dict[str, str] = {
    "topic": "topic",
    "title": "title",
    "keyword": "keyword",
    "author": "author",
    "department": "department",
    "subject": "subject",
    "mentor": "teacher",
    "year": "year",
}
DEGREES = {"both": "0", "phd": "1", "master": "2"}
SORTS = {"title": "1", "year": "2"}

_TOTAL = re.compile(r"共\s*(\d+)\s*条记录")
_PAGE = re.compile(r"page=(\d+)")
_PAPER_LINK = re.compile(r"paper_link\.asp\?paperid=(\d+)(?:&(?:amp;)?link_type=([a-z]+))?")
_DETAIL_LINK = re.compile(r"sub2\.asp\?paperid=(\d+)")


def build_url(
    content: str,
    by: str = "topic",
    degree: str = "both",
    sort: str = "year",
    page: int = 1,
) -> str:
    token = FIELDS.get(by, "topic")
    xuewei = DEGREES.get(degree, "0")
    px = SORTS.get(sort, "2")
    return (
        f"{SEARCH_BASE}?content={quote(content)}&choose_key={token}"
        f"&xuewei={xuewei}&px={px}&page={page}"
    )


def _text(node) -> str:
    return " ".join(node.text_content().split()) if node is not None else ""


def _cell_values(tr) -> list[str]:
    return [_text(td) for td in tr.xpath("./td")]


def parse_results(html: str) -> list[ThesisRecord]:
    """Parse the 9-column results table; rows are skipped when malformed."""
    if not html.strip():
        return []
    tree = LH.fromstring(html)
    records: list[ThesisRecord] = []
    for tr in tree.xpath("//table//tr"):
        cells = _cell_values(tr)
        if len(cells) != 9 or cells[0] == "序号":
            continue

        hrefs = tr.xpath(".//a/@href")
        paperid = link_type = ""
        has_fulltext = False
        for href in hrefs:
            match = _PAPER_LINK.search(href)
            if match:
                paperid, link_type = match.group(1), match.group(2) or "yanjiu"
                has_fulltext = True
                break
        if not paperid:
            for href in hrefs:
                match = _DETAIL_LINK.search(href)
                if match:
                    paperid = match.group(1)
                    break
        if not paperid:
            continue

        records.append(
            ThesisRecord(
                paperid=paperid,
                title_zh=cells[1],
                author=cells[2],
                year=cells[7],
                degree=cells[6],
                department=cells[3],
                major=cells[4],
                mentor=cells[5],
                link_type=link_type,
                has_fulltext=has_fulltext,
            )
        )
    return records


def parse_total(html: str) -> int:
    tree = LH.fromstring(html)
    text = " ".join(tree.text_content().split())
    match = _TOTAL.search(text)
    return int(match.group(1)) if match else 0


def parse_last_page(html: str) -> int:
    tree = LH.fromstring(html)
    pages = [int(n) for n in _PAGE.findall(html)]
    for node in tree.xpath('//div[contains(@class, "pagination")]'):
        pages.extend(int(n) for n in _PAGE.findall(LH.tostring(node, encoding="unicode")))
    return max(pages) if pages else 1
