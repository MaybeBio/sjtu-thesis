"""`sjtu-thesis doctor` — tell the user exactly what is in the way."""

from __future__ import annotations

import os
from dataclasses import dataclass

import typer
from rich.console import Console
from rich.table import Table

from ..client import USER_AGENT  # noqa: F401  (keeps UA import local to this module)
from ..errors import AuthRequired, CampusNetworkRequired, ImageNotReady
from ..reader import READER_BASE, image_url, open_reader, resolve_fid
from ..search import build_url
from .common import EXIT_AUTH, EXIT_CAMPUS, EXIT_FAIL, handle_errors
from .deps import make_client

console = Console()
DEFAULT_PROBE = "160315"
PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""
    hint: str = ""


def _check_proxy() -> Check:
    found = [name for name in PROXY_VARS if os.environ.get(name)]
    if found:
        return Check("proxy", True, f"已设置 {found[0]}")
    return Check(
        "proxy",
        False,
        "未检测到代理环境变量",
        "正文图片只对校内网络出口提供。请连接校园 VPN，并确认 HTTP_PROXY/HTTPS_PROXY 已生效。",
    )


def _check_site(client) -> Check:
    try:
        html = client.get_html(build_url("机器学习"))
    except CampusNetworkRequired as exc:
        return Check("site", False, str(exc), "检查 VPN/代理设置。")
    except AuthRequired as exc:
        return Check("site", False, str(exc), "运行 `sjtu-thesis login` 重新登录。")
    except Exception as exc:  # noqa: BLE001 - doctor must not crash
        return Check("site", False, f"{type(exc).__name__}: {exc}", "检查网络连通性。")
    if "条记录" in html:
        return Check("site", True, "检索页可读")
    return Check("site", False, "检索页内容异常", "站点可能改版或会话异常，请重试或重新登录。")


def _check_image(client, probe_paperid: str) -> Check:
    prefix = "probe"
    try:
        fid = resolve_fid(client, probe_paperid)
        prefix = open_reader(client, fid).store_prefix
    except CampusNetworkRequired as exc:
        return Check("image", False, str(exc), "正文图片需要校内网络：请连接校园 VPN 或代理。")
    except Exception:
        pass  # fall through: the egress test still works with a probe prefix

    try:
        data = client.get_image(image_url(prefix, 1), f"{READER_BASE}pdfindex.jsp")
    except CampusNetworkRequired as exc:
        return Check("image", False, str(exc), "正文图片需要校内网络：请连接校园 VPN 或代理。")
    except AuthRequired as exc:
        return Check("image", False, str(exc), "运行 `sjtu-thesis login` 重新登录。")
    except ImageNotReady:
        return Check("image", True, "图片服务可达（示例页未生成，属正常）")
    except Exception as exc:  # noqa: BLE001
        return Check("image", False, f"{type(exc).__name__}: {exc}", "检查网络与站点状态。")
    return Check("image", True, f"示例页 {len(data)} 字节")


def run_checks(client_factory, probe_paperid: str = DEFAULT_PROBE) -> list[Check]:
    """Run every diagnostic; each one reports itself instead of raising."""
    checks = [_check_proxy()]
    try:
        client = client_factory()
    except AuthRequired as exc:
        checks.append(Check("site", False, str(exc), "运行 `sjtu-thesis login` 重新登录。"))
        checks.append(Check("session", False, str(exc), "运行 `sjtu-thesis login` 重新登录。"))
        checks.append(Check("image", False, str(exc), "运行 `sjtu-thesis login` 重新登录。"))
        return checks

    site = _check_site(client)
    checks.append(site)
    checks.append(
        Check(
            "session",
            site.ok,
            "会话有效" if site.ok else "会话无法读取检索页",
            "" if site.ok else "运行 `sjtu-thesis login` 重新登录。",
        )
    )
    checks.append(_check_image(client, probe_paperid))
    return checks


def doctor_command(
    probe_paperid: str = typer.Option(DEFAULT_PROBE, "--probe", help="用于探测的 paperid"),
) -> None:
    """检查登录、网络与站点是否就绪。"""
    with handle_errors():
        checks = run_checks(make_client, probe_paperid=probe_paperid)

        table = Table(title="环境检查")
        table.add_column("项目", style="cyan", no_wrap=True)
        table.add_column("结果", no_wrap=True)
        table.add_column("说明", overflow="fold")
        table.add_column("建议", overflow="fold")
        for check in checks:
            table.add_row(
                check.name,
                "[green]通过[/green]" if check.ok else "[red]失败[/red]",
                check.detail,
                check.hint,
            )
        console.print(table)

        failed = [c for c in checks if not c.ok]
        if not failed:
            return
        if any(c.name == "session" for c in failed):
            raise SystemExit(EXIT_AUTH)
        if any(c.name in ("image", "proxy") for c in failed):
            raise SystemExit(EXIT_CAMPUS)
        raise SystemExit(EXIT_FAIL)
