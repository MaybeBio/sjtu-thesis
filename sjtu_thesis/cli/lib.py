"""`sjtu-thesis lib ...` — inspect and verify the local library."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .common import EXIT_FAIL, handle_errors
from .deps import open_store

lib_app = typer.Typer(no_args_is_help=True, help="本地库检索、状态与校验。")
console = Console()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _page_count(path: Path) -> int | None:
    try:
        import pymupdf
    except ImportError:  # pragma: no cover
        import fitz as pymupdf  # type: ignore[no-redef]
    try:
        with pymupdf.open(path) as doc:
            return doc.page_count
    except Exception:
        return None


def _verify_row(row: dict) -> list[str]:
    """Return the reasons this download record is not trustworthy."""
    problems: list[str] = []
    if row.get("incomplete"):
        problems.append("缺页（曾生成占位页）")
    if row.get("missing_pages"):
        problems.append(f"缺页 {row['missing_pages']}")
    pdf_path = row.get("pdf_path")
    if not pdf_path:
        problems.append("没有 PDF 路径")
        return problems
    path = Path(pdf_path)
    if not path.exists():
        problems.append("文件不存在")
        return problems
    if row.get("sha256") and _sha256(path) != row["sha256"]:
        problems.append("sha256 不匹配")
    pages = _page_count(path)
    if pages is None:
        problems.append("PDF 无法打开")
    elif row.get("pages_total") and pages != row["pages_total"]:
        problems.append(f"页数 {pages} != 记录 {row['pages_total']}")
    return problems


@lib_app.command("search")
def lib_search_command(
    query: str = typer.Argument(..., help="在题名/作者/关键词/摘要中检索"),
    limit: int = typer.Option(20, "--limit", help="返回条数"),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    """在本地库中检索。"""
    from dataclasses import asdict

    with handle_errors():
        store = open_store()
        records = store.search(query, limit=limit)
        if as_json:
            typer.echo(json.dumps([asdict(r) for r in records], ensure_ascii=False, indent=2))
            return
        table = Table(title=f"本地库检索「{query}」：{len(records)} 条")
        table.add_column("paperid", style="cyan", no_wrap=True)
        table.add_column("题名", overflow="fold")
        table.add_column("作者", no_wrap=True)
        table.add_column("年份", no_wrap=True)
        table.add_column("学位", no_wrap=True)
        for rec in records:
            table.add_row(rec.paperid, rec.title_zh, rec.author, rec.year, rec.degree)
        console.print(table)


@lib_app.command("list")
def lib_list_command(
    status: str = typer.Option(None, "--status", help="done/failed/pending/embargoed"),
    limit: int = typer.Option(50, "--limit", help="返回条数"),
) -> None:
    """列出下载记录。"""
    with handle_errors():
        store = open_store()
        rows = store.list_downloads(status=status, limit=limit)
        table = Table(title=f"下载记录（{len(rows)} 条）")
        table.add_column("paperid", style="cyan", no_wrap=True)
        table.add_column("状态", no_wrap=True)
        table.add_column("题名", overflow="fold")
        table.add_column("页数", justify="right")
        table.add_column("大小", justify="right")
        table.add_column("备注", overflow="fold")
        for row in rows:
            size = row.get("bytes") or 0
            table.add_row(
                row["paperid"],
                row["status"],
                row.get("title_zh") or "",
                str(row.get("pages_total") or "-"),
                f"{size / 1e6:.1f} MB" if size else "-",
                (row.get("last_error") or "")[:60],
            )
        console.print(table)


@lib_app.command("stats")
def lib_stats_command() -> None:
    """汇总本地库规模。"""
    with handle_errors():
        stats = open_store().stats()
        typer.echo(f"论文记录：{stats['theses']} 条")
        for status, count in sorted(stats["downloads"].items()):
            typer.echo(f"  {status}: {count}")
        typer.echo(f"已下载总量：{stats['bytes'] / 1e6:.1f} MB")


@lib_app.command("verify")
def lib_verify_command(
    fix: bool = typer.Option(False, "--fix", help="把有问题的记录重置为 pending"),
) -> None:
    """校验已下载的 PDF 是否完整、未损坏。"""
    with handle_errors():
        store = open_store()
        rows = [r for r in store.list_downloads(limit=100000) if r["status"] == "done"]
        failures = 0
        table = Table(title=f"校验 {len(rows)} 篇")
        table.add_column("paperid", style="cyan", no_wrap=True)
        table.add_column("问题", overflow="fold")
        for row in rows:
            problems = _verify_row(row)
            if not problems:
                continue
            failures += 1
            table.add_row(row["paperid"], "；".join(problems))
            if fix:
                store.set_download(row["paperid"], status="pending")
        if failures:
            console.print(table)
            typer.echo(f"{failures} 篇有问题。", err=True)
            if fix:
                typer.echo("已重置为 pending，可重新下载。", err=True)
            raise SystemExit(EXIT_FAIL)
        typer.echo("全部通过。")


EXPORT_COLUMNS = (
    "paperid",
    "title_zh",
    "title_en",
    "author",
    "mentor",
    "degree",
    "year",
    "department",
    "major",
    "keywords",
    "pdf_path",
    "pages_done",
    "pages_total",
    "incomplete",
)


CSV_HEADERS = {
    "paperid": "paperid",
    "title_zh": "题名",
    "title_en": "英文题名",
    "author": "作者",
    "mentor": "导师",
    "degree": "学位",
    "year": "年份",
    "department": "院系",
    "major": "专业",
    "keywords": "关键词",
    "pdf_path": "文件路径",
    "pages_done": "已下载页数",
    "pages_total": "总页数",
    "incomplete": "缺页标记",
}


def export_rows(rows: list[dict], fmt: str) -> str:
    """Render library rows as CSV, JSON or BibTeX."""
    fmt = (fmt or "csv").lower()
    if fmt == "json":
        return json.dumps(
            [{col: row.get(col) for col in EXPORT_COLUMNS} for row in rows],
            ensure_ascii=False,
            indent=2,
        )
    if fmt == "bibtex":
        return "\n\n".join(_bibtex_entry(row) for row in rows)
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([CSV_HEADERS[col] for col in EXPORT_COLUMNS])
    for row in rows:
        writer.writerow(
            row.get(col) if row.get(col) is not None else "" for col in EXPORT_COLUMNS
        )
    return buffer.getvalue()


def _bibtex_entry(row: dict) -> str:
    degree = row.get("degree") or ""
    kind = "phdthesis" if "博士" in degree else "mastersthesis"
    kind_zh = "博士学位论文" if "博士" in degree else "硕士学位论文"
    title = str(row.get("title_zh") or "").replace("{", "").replace("}", "")
    author = str(row.get("author") or "").replace("{", "").replace("}", "")
    return (
        f"@{kind}{{sjtu{row.get('paperid', '')},\n"
        f"  title = {{{title}}},\n"
        f"  author = {{{author}}},\n"
        f"  school = {{Shanghai Jiao Tong University}},\n"
        f"  year = {{{row.get('year') or ''}}},\n"
        f"  type = {{{kind_zh}}}\n"
        f"}}"
    )


@lib_app.command("export")
def lib_export_command(
    fmt: str = typer.Option("csv", "--format", help="csv/json/bibtex"),
    out: Path = typer.Option(None, "--out", help="输出文件（缺省写 stdout）"),
    status: str = typer.Option(None, "--status", help="只导出某状态"),
) -> None:
    """导出本地库清单。"""
    with handle_errors():
        store = open_store()
        rows = store.list_theses_with_downloads(status=status)
        text = export_rows(rows, fmt)
        if out is None:
            typer.echo(text)
        else:
            encoding = "utf-8-sig" if fmt.lower() == "csv" else "utf-8"
            Path(out).write_text(text, encoding=encoding)
            typer.echo(f"已写入 {out}")
