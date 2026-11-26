"""Reader page: resolve a paper to an fid, read its session, build image URLs."""

from __future__ import annotations

import re
from urllib.parse import urljoin

import lxml.html as LH

from .client import LOGIN_HOST, Client
from .errors import AuthRequired, ResolveError
from .models import ReadSession

READER_BASE = "http://thesis.lib.sjtu.edu.cn:8443/read/"
PAPER_LINK = "http://thesis.lib.sjtu.edu.cn/paper_link.asp"
_FID = re.compile(r"fid=([^&\"'#\s]+)")
_MAX_HOPS = 8
DEFAULT_WIDTH, DEFAULT_HEIGHT = 1000, 1414


def _fid_in(url: str) -> str | None:
    match = _FID.search(url or "")
    return match.group(1) if match else None


def resolve_fid(client: Client, paperid: str, link_type: str = "yanjiu") -> str:
    """Follow ``paper_link.asp`` through its 302 chain and return the fid."""
    url = f"{PAPER_LINK}?paperid={paperid}&link_type={link_type}"
    for _ in range(_MAX_HOPS):
        fid = _fid_in(url)
        if fid:
            return fid
        resp = client.request(url, allow_redirects=False)
        location = resp.headers.get("Location")
        if location and LOGIN_HOST in location:
            # The session lapsed mid-run: refresh once, then replay the hop.
            if client.refresh_session():
                continue
            raise AuthRequired("登录状态已失效，请先运行 `sjtu-thesis login`。")
        if resp.status_code in (301, 302, 303, 307, 308) and location:
            url = urljoin(url, location)
            continue
        break
    fid = _fid_in(url)
    if fid:
        return fid
    raise ResolveError(f"无法定位论文正文（paperid={paperid}），可能已撤下或链接类型不符。")


def _value(tree, element_id: str) -> str | None:
    values = tree.xpath(f'//input[@id="{element_id}"]/@value')
    return values[0] if values else None


def parse_reader(html: str) -> ReadSession:
    """Read the reader's hidden inputs. ``null`` counts as missing."""
    tree = LH.fromstring(html)
    prefix = (_value(tree, "sm_img_url") or "").strip()
    raw_total = (_value(tree, "endpage") or _value(tree, "pageCount") or "").strip()

    if not prefix or prefix == "null":
        raise ResolveError("阅读器没有给出图片前缀（sm_img_url），该论文可能暂不可读。")
    if not raw_total.isdigit() or int(raw_total) <= 0:
        raise ResolveError("阅读器没有给出有效页数（endpage）。")

    def _dim(name: str, default: int) -> int:
        raw = (_value(tree, name) or "").strip()
        return int(raw) if raw.isdigit() else default

    return ReadSession(
        fid=(_value(tree, "fid") or "").strip(),
        store_prefix=prefix,
        page_total=int(raw_total),
        page_width=_dim("pagewidth", DEFAULT_WIDTH),
        page_height=_dim("pageheight", DEFAULT_HEIGHT),
    )


def open_reader(client: Client, fid: str) -> ReadSession:
    html = client.get_html(f"{READER_BASE}pdfindex.jsp?fid={fid}")
    return parse_reader(html)


def image_url(prefix: str, page: int) -> str:
    return f"{READER_BASE}store/{prefix}/P01_{page:05d}.jpg"
