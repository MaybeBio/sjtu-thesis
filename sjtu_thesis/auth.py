"""JAccount authentication: QR rendering and local session storage.

Only cookies are stored — never a username or password. The session file is
written with mode 0600 because those cookies are bearer credentials for the
library account.
"""

from __future__ import annotations

import io
import json
import os
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import requests
import segno
import zxingcpp
from PIL import Image

from .errors import AuthRequired, AuthTimeout

LOGIN_PAGE = "http://thesis.lib.sjtu.edu.cn/"


@dataclass
class SessionState:
    cookies: list[dict] = field(default_factory=list)
    saved_at: str = ""
    source: str = "qr"

    def to_dict(self) -> dict:
        return {"cookies": self.cookies, "saved_at": self.saved_at, "source": self.source}

    @classmethod
    def from_dict(cls, data: dict) -> SessionState:
        return cls(
            cookies=list(data.get("cookies") or []),
            saved_at=str(data.get("saved_at") or ""),
            source=str(data.get("source") or "qr"),
        )


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


class AuthStore:
    """Reads and writes the cookie state file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> SessionState | None:
        if not self.path.exists():
            return None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not data.get("cookies"):
            return None
        return SessionState.from_dict(data)

    def save(self, state: SessionState) -> None:
        if not state.saved_at:
            state.saved_at = _now()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(state.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def remove(self) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def state_to_session(state: SessionState) -> requests.Session:
    """Build a requests session that replays the stored cookies.

    ``trust_env`` stays on: the reader only serves page images to campus
    network egress, which on this machine arrives through HTTP(S)_PROXY.
    """
    sess = requests.Session()
    sess.trust_env = True
    for cookie in state.cookies:
        sess.cookies.set(
            cookie.get("name", ""),
            cookie.get("value", ""),
            domain=cookie.get("domain"),
            path=cookie.get("path", "/"),
        )
    return sess


def _matrix_to_ascii(matrix) -> str:
    """Render a module matrix with half blocks (two module rows per text row)."""
    rows = [list(r) for r in matrix]
    width = len(rows[0]) if rows else 0
    quiet = 2
    lines: list[str] = []
    for y in range(0, len(rows), 2):
        top = rows[y]
        bottom = rows[y + 1] if y + 1 < len(rows) else [0] * width
        chars = []
        for x in range(width):
            t, b = bool(top[x]), bool(bottom[x])
            chars.append("█" if t and b else "▀" if t else "▄" if b else " ")
        lines.append(" " * quiet + "".join(chars) + " " * quiet)
    pad = " " * (width + 2 * quiet)
    return "\n".join([pad] * quiet + lines + [pad] * quiet)


def qr_ascii(png: bytes) -> str:
    """Decode a QR screenshot and re-render it for a terminal.

    We decode and re-encode rather than guessing the module grid from the
    screenshot: the site's PNG is scaled/antialiased, and a wrong grid still
    "looks like" a QR while scanning as garbage.
    """
    result = zxingcpp.read_barcode(Image.open(io.BytesIO(png)))
    text = getattr(result, "text", None)
    if not text:
        raise ValueError("二维码解码失败，请改用 PNG 文件扫码")
    qr = segno.make(text, error="m")
    return _matrix_to_ascii(qr.matrix)


def session_state_from_storage(raw: Any) -> SessionState:
    """Build our state from a Playwright ``storage_state()`` dict."""
    return SessionState(cookies=list(raw.get("cookies") or []), saved_at=_now(), source="qr")


def storage_state_for_browser(state: SessionState) -> Any:
    """Build the ``storage_state`` dict Playwright expects from our state."""
    return {"cookies": list(state.cookies), "origins": []}


SEARCH_PROBE = "http://thesis.lib.sjtu.edu.cn/sub.asp?content=%E6%9C%BA%E5%99%A8&choose_key=topic&xuewei=0&px=2&page=1"


def _cache_dir() -> Path:
    from platformdirs import user_cache_dir

    path = Path(user_cache_dir("sjtu-thesis"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _wait_for_login(page, timeout: float, on_qr, poll: float = 1.0) -> None:
    """Poll the login page until the thesis domain is reached, showing QR codes."""
    deadline = time.monotonic() + timeout
    last_src = None
    while time.monotonic() < deadline:
        url = page.url or ""
        if "thesis.lib.sjtu.edu.cn" in url and "jaccount" not in url:
            return
        try:
            src = page.locator("#qr-img").get_attribute("src", timeout=2000)
        except Exception:
            src = None
        if src and src != last_src:
            last_src = src
            try:
                png = page.locator("#qr-img").screenshot()
            except Exception:
                png = b""
            if png:
                png_path = _cache_dir() / "qr.png"
                png_path.write_bytes(png)
                try:
                    art = qr_ascii(png)
                except ValueError:
                    art = f"（二维码无法在终端绘制，请打开图片扫码：{png_path}）"
                if on_qr is not None:
                    on_qr(art)
                else:
                    print(art, flush=True)
        page.wait_for_timeout(int(poll * 1000))
    raise AuthTimeout(f"{timeout:.0f} 秒内未完成扫码登录，请重试。")


def login(timeout: float = 300.0, on_qr=None) -> SessionState:
    """Open JAccount in a headless browser and wait for a phone scan."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        )
        ctx = browser.new_context(locale="zh-CN", ignore_https_errors=True)
        page = ctx.new_page()
        page.set_default_timeout(30000)
        try:
            page.goto(LOGIN_PAGE, wait_until="domcontentloaded")
            _wait_for_login(page, timeout, on_qr)
            state = session_state_from_storage(ctx.storage_state())
        finally:
            ctx.close()
            browser.close()
    if not state.cookies:
        raise AuthTimeout("登录流程结束但没有拿到任何 cookie。")

    # Verify before handing the state back: a scan that ended on the wrong
    # page would otherwise be stored and fail confusingly later.
    from .client import Client

    client = Client(state_to_session(state))
    html = client.get_html(SEARCH_PROBE, expect_table=True)
    if "<table" not in html.lower() and "共 0 条记录" not in html:
        raise AuthRequired("登录后仍无法读取检索页，请重试 `sjtu-thesis login`。")
    return state


def refresh(state: SessionState, timeout: float = 60.0) -> SessionState | None:
    """Silently re-establish the ASP session from still-valid SSO cookies.

    Plain HTTP cannot do this: the site answers the redirect but drops the
    query string, so the search page comes back without results. A browser
    navigation replays the SSO handshake properly, so that is what we use.
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
        )
        ctx = browser.new_context(
            storage_state=storage_state_for_browser(state),
            locale="zh-CN",
            ignore_https_errors=True,
        )
        page = ctx.new_page()
        page.set_default_timeout(30000)
        try:
            page.goto(SEARCH_PROBE, wait_until="domcontentloaded")
            page.wait_for_timeout(1000)
            url = page.url or ""
            if "thesis.lib.sjtu.edu.cn" not in url or "jaccount" in url:
                return None
            html = page.content()
            if "<table" not in html.lower() and "共 0 条记录" not in html:
                return None
            fresh = session_state_from_storage(ctx.storage_state())
        except Exception:
            return None
        finally:
            ctx.close()
            browser.close()
    return fresh if fresh.cookies else None
