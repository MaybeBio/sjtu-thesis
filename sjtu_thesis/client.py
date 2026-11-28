"""HTTP client: proxy-aware session, throttling, and failure classification.

The site has three failure modes that all look like "a page came back":
an expired session (redirect to JAccount, or a table-less page), a missing
campus network (an 82-byte ``不能打开`` stub), and page images that the server
has not generated yet (404). Each gets its own exception here so callers
can react correctly instead of retrying blindly.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable

import requests

from .errors import (
    AuthRequired,
    CampusNetworkRequired,
    ImageNotReady,
    IntegrityError,
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)
LOGIN_HOST = "jaccount.sjtu.edu.cn"
CANNOT_OPEN = "不能打开"
_EMPTY_RESULT = re.compile(r"共\s*0\s*条记录")
MIN_JPEG_BYTES = 5000


def is_empty_result(html: str) -> bool:
    """True when the page says the query legitimately matched nothing.

    The site renders the count as ``共 <font color=…>0 </font> 条记录``, so the
    tags have to go before the text is matched.
    """
    text = re.sub(r"<[^>]+>", " ", html)
    return _EMPTY_RESULT.search(text) is not None


def _looks_like_login(resp: requests.Response) -> bool:
    urls = [resp.url or ""]
    urls.extend(getattr(h, "url", "") or "" for h in getattr(resp, "history", ()))
    return any(LOGIN_HOST in u for u in urls)


class Client:
    """Thin wrapper over ``requests.Session`` with the site's rules baked in."""

    def __init__(
        self,
        sess: requests.Session,
        *,
        min_interval: float = 0.12,
        refresh: Callable[[], bool] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = 30.0,
    ) -> None:
        self._sess = sess
        self._min_interval = min_interval
        self._refresh = refresh
        self._sleep = sleep
        self._timeout = timeout
        self._last_request = 0.0
        # One Client is shared by the downloader's worker threads, and
        # requests.Session is not thread-safe. Requests are already paced at
        # >= min_interval, so serialising them costs nothing real.
        self._request_lock = threading.Lock()

    # -- internals ---------------------------------------------------------
    def _throttle(self) -> None:
        now = time.monotonic()
        wait = self._min_interval - (now - self._last_request)
        if self._last_request and wait > 0:
            self._sleep(wait)
        self._last_request = time.monotonic()

    def _request(
        self,
        url: str,
        *,
        referer: str | None = None,
        allow_redirects: bool = True,
        extra_headers: dict[str, str] | None = None,
    ) -> requests.Response:
        headers = {"User-Agent": USER_AGENT, "Accept-Language": "zh-CN,zh;q=0.9"}
        if referer:
            headers["Referer"] = referer
        if extra_headers:
            headers.update(extra_headers)
        with self._request_lock:
            self._throttle()
            return self._sess.get(
                url, headers=headers, allow_redirects=allow_redirects, timeout=self._timeout
            )

    def _try_refresh(self) -> bool:
        return bool(self._refresh and self._refresh())

    def set_session(self, sess: requests.Session) -> None:
        """Swap the underlying session (used after a silent re-login)."""
        self._sess = sess

    def refresh_session(self) -> bool:
        """Public hook for callers that walk redirects themselves."""
        return self._try_refresh()

    # -- public ------------------------------------------------------------
    def request(
        self,
        url: str,
        *,
        referer: str | None = None,
        allow_redirects: bool = False,
        extra_headers: dict[str, str] | None = None,
    ) -> requests.Response:
        """Raw request for callers that walk redirect chains themselves."""
        return self._request(
            url,
            referer=referer,
            allow_redirects=allow_redirects,
            extra_headers=extra_headers,
        )

    def get_html(self, url: str, *, expect_table: bool = False) -> str:
        """Fetch a page as UTF-8 text, refreshing the session once if needed.

        ``expect_table`` marks pages that always contain a data table when the
        session is healthy (search results, details, reader). A 200 response
        with no table and no ``共 0 条记录`` means the session silently lapsed.
        """
        for attempt in range(2):
            resp = self._request(url)
            auth_suspect = _looks_like_login(resp)

            html = resp.content.decode("utf-8", "replace")
            if CANNOT_OPEN in html[:400]:
                raise CampusNetworkRequired(
                    "阅读器返回「不能打开」：正文图片需要校内网络。请连接校园网或 VPN 后重试，"
                    "并确认 HTTP_PROXY/HTTPS_PROXY 已生效（可运行 `sjtu-thesis doctor` 检查）。"
                )
            if not auth_suspect and expect_table and "<table" not in html.lower():
                auth_suspect = not is_empty_result(html)

            if not auth_suspect:
                return html
            if attempt == 0 and self._try_refresh():
                continue
            raise AuthRequired("登录状态已失效，请先运行 `sjtu-thesis login`。")
        raise AuthRequired("登录状态已失效，请先运行 `sjtu-thesis login`。")

    def get_image(self, url: str, referer: str) -> bytes:
        """Fetch one page JPEG, classifying the site's known failure modes."""
        resp = self._request(url, referer=referer)
        body = resp.content
        if resp.status_code == 404:
            raise ImageNotReady(f"页面图片尚未生成：{url}")
        if resp.status_code >= 500:
            raise ImageNotReady(f"服务端暂不可用（{resp.status_code}）：{url}")
        if CANNOT_OPEN in body[:400].decode("utf-8", "replace"):
            raise CampusNetworkRequired(
                "正文图片返回「不能打开」：需要校内网络出口。请连接校园网或 VPN 后重试。"
            )
        if not body.startswith(b"\xff\xd8") or len(body) <= MIN_JPEG_BYTES:
            raise IntegrityError(
                f"页面图片内容异常（{len(body)} 字节）：{url}"
            )
        return body
