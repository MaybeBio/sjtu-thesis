"""JAccount authentication: QR rendering and local session storage.

Only cookies are stored — never a username or password. The session file is
written with mode 0600 because those cookies are bearer credentials for the
library account.
"""

from __future__ import annotations

import io
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import requests
import segno
import zxingcpp
from PIL import Image

from .errors import AuthRequired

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
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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
