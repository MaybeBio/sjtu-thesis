# sjtu-thesis CLI 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付 `sjtu-thesis` CLI——一次扫码登录后，能检索、采集元数据、稳定下载整篇学位论文为 PDF，并维护可检索的本地库。

**Architecture:** requests 为主链路（检索/详情/阅读器/取图/合成 PDF），Playwright 只出现在登录与静默刷新这两条窄路径上。图片按"服务端异步生成、404 属常态"处理：轮询到齐或明确列缺页。状态全部落 SQLite，支持断点续传与批量重跑。

**Tech Stack:** Python ≥3.11（本机 3.14.3）、typer、rich、requests、lxml、PyMuPDF、Playwright、segno + zxing-cpp（终端二维码）、SQLite FTS5、pytest。

**Spec:** `docs/superpowers/specs/2026-11-26-sjtu-thesis-cli-design.md`

## Global Constraints

- Python `>=3.11`；依赖下限：`typer>=0.12`、`rich>=13`、`requests>=2.31`、`lxml>=5`、`pymupdf>=1.24`、`playwright>=1.40`、`segno>=1.6`、`zxing-cpp>=2.2`、`pillow>=10`、`platformdirs>=4`。
- 所有 HTTP 必须经 `client.Client`；HTML 一律 `resp.content` + `HTMLParser(encoding="utf-8")`，**禁止**用 `resp.text`（服务器不报 charset，会退化成 ISO-8859-1）。
- `requests.Session.trust_env = True`：必须尊重 `HTTP_PROXY/HTTPS_PROXY`（正文图片只认校内网络出口）。
- 凭据只存 cookie 状态，**绝不**存账号密码；`session.json` 权限 `0600`。
- 路径一律走 XDG（`platformdirs`）：配置 `~/.config/sjtu-thesis/`，数据 `~/.local/share/sjtu-thesis/`。
- 并发默认值：篇级 `--jobs 2`，页级 `--page-workers 2`；页图最小间隔 0.12s。
- 退出码：`0` 成功；`1` 一般失败；`2` 标题歧义；`3` 需要登录；`4` 需要校内网络。
- 用户可见文案用中文，代码标识符用英文。
- 截断/命名：`{year}_{degree}_{author}_{title}_{paperid}.pdf`，去掉 `/ \ : * ? " < > |`，整体 ≤150 字节。
- 每个提交以 `Co-Authored-By: Claude Code <noreply@anthropic.com>` 结尾。

## Review Focus

1. **长批量中途会话过期**：检索页可能返回 200 但无数据表、结果为空——必须静默刷新一次后继续，而不是把这批静默归零。
2. **服务端尚未生成页面图片**：404 是常态，必须轮询到 `endpage` 齐；超时后明确列出缺页号，不能当"下完了"。
3. **同名/近同名论文**：`download --title` 命中多条时列候选退出，绝不自动挑第一条。
4. **异常但合法的页面**：`sm_img_url="null"`、空结果页（无 table、有「共 0 条记录」）、保密论文（无 `paper_link`）——三种都要给出各自正确的结论，不能笼统报失败。
5. **没有校园网出口**：图片请求返回 82 字节「不能打开」HTML，必须立刻报"需要校内网络"，不能当作图片损坏重试到超时。

---

### Task 1: 仓库骨架与依赖

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `README.md`, `sjtu_thesis/__init__.py`, `sjtu_thesis/cli/__init__.py`, `tests/__init__.py`, `tests/conftest.py`

**Interfaces:**
- Produces: 可 `uv pip install -e .` 的包；`sjtu_thesis.__version__ = "0.1.0"`；pytest 能收集 `tests/`。

- [ ] **Step 1: 初始化仓库与目录**

```bash
cd /data2/sjtu_thesis && git init -q && mkdir -p sjtu_thesis/cli tests/unit tests/live tests/fixtures docs/superpowers/plans
```

`.gitignore` 写入：`.venv/`、`__pycache__/`、`*.egg-info/`、`.pytest_cache/`、`.mypy_cache/`、`.ruff_cache/`、`theses/`、`*.pdf`、`session*.json`、`storage_state*.json`、`.work/`。

- [ ] **Step 2: 写 `pyproject.toml`**

`[project]`：`name="sjtu-thesis"`、`version="0.1.0"`、`requires-python=">=3.11"`、`dependencies` 取 Global Constraints 的七个运行时依赖 + `pillow`；`[project.scripts] sjtu-thesis = "sjtu_thesis.cli.app:main"`；`[tool.pytest.ini_options]`：`testpaths=["tests"]`、`markers=["live: needs campus network and a real session"]`；`[tool.ruff] line-length = 100`；`[tool.setuptools.packages.find] include=["sjtu_thesis*"]`。

- [ ] **Step 3: 建虚拟环境并安装**

```bash
cd /data2/sjtu_thesis && uv venv --python 3.14 .venv && uv pip install --python .venv/bin/python -e ".[dev]"
```

`[project.optional-dependencies] dev = ["pytest>=8", "ruff", "mypy"]`。

- [ ] **Step 4: 验证**

Run: `.venv/bin/python -c "import sjtu_thesis; print(sjtu_thesis.__version__)"` 与 `.venv/bin/pytest -q`
Expected: 打印 `0.1.0`；pytest 退出码 5（尚无测试）且无 import 错误。

- [ ] **Step 5: 提交**

```bash
git add -A && git commit -m "chore: scaffold sjtu-thesis package" -m "Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 2: 异常层次与数据模型

**Files:**
- Create: `sjtu_thesis/errors.py`, `sjtu_thesis/models.py`
- Test: `tests/unit/test_models.py`

**Interfaces:**
- Produces:
  - `errors.py`：`SjtuThesisError`；子类 `AuthRequired`、`AuthTimeout`、`CampusNetworkRequired`、`ResolveError`、`ImageNotReady`、`IntegrityError`、`TransientError`、`Embargoed`、`NotFound`；`IncompleteThesis(SjtuThesisError)` 带 `.missing: list[int]`；`AmbiguousTitle` 带 `.candidates: list[ThesisRecord]`。
  - `models.py`：`@dataclass(frozen=True) ThesisRecord(paperid, title_zh, author, year, degree, department="", major="", mentor="", link_type="", title_en="", keywords="", abstract="", has_fulltext=True)`；`@dataclass(frozen=True) ReadSession(fid, store_prefix, page_total, page_width, page_height)`。

- [ ] **Step 1: 写失败测试**

```python
def test_incomplete_thesis_carries_missing_pages():
    from sjtu_thesis.errors import IncompleteThesis
    err = IncompleteThesis("缺页", missing=[12, 13])
    assert err.missing == [12, 13]
    assert "缺页" in str(err)


def test_thesis_record_defaults():
    from sjtu_thesis.models import ThesisRecord
    rec = ThesisRecord(paperid="160315", title_zh="题名", author="作者", year="2025", degree="硕士")
    assert rec.has_fulltext is True
    assert rec.link_type == ""
```

- [ ] **Step 2: 运行确认失败** — `.venv/bin/pytest tests/unit/test_models.py -q` → `ModuleNotFoundError`。

- [ ] **Step 3: 实现** — `IncompleteThesis.__init__(self, message, *, missing: list[int])` 调 `super().__init__(message)` 后保存属性；`AmbiguousTitle.__init__(self, message, *, candidates)` 同理。

- [ ] **Step 4: 运行确认通过** — 同上命令 → 2 passed。

- [ ] **Step 5: 提交** — `git add -A && git commit -m "feat: add error hierarchy and data models"`

---

### Task 3: 路径与文件命名

**Files:**
- Create: `sjtu_thesis/paths.py`
- Test: `tests/unit/test_paths.py`

**Interfaces:**
- Produces：`config_dir() -> Path`、`data_dir() -> Path`、`session_path() -> Path`、`library_path() -> Path`、`sanitize_filename(name: str, max_bytes: int = 150) -> str`、`pdf_name(rec: ThesisRecord) -> str`、`work_dir(out: Path, paperid: str) -> Path`。

- [ ] **Step 1: 写失败测试**

```python
def test_sanitize_strips_illegal_and_truncates_bytes():
    from sjtu_thesis.paths import sanitize_filename
    assert sanitize_filename('a/b\\c:d*e?f"g<h>i|j') == "abcdefghij"
    out = sanitize_filename("中" * 200)
    assert len(out.encode("utf-8")) <= 150
    assert out and not out.endswith(" ")


def test_pdf_name_shape():
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.paths import pdf_name
    rec = ThesisRecord(paperid="160315", title_zh="量子纠缠态检测", author="陆心怡",
                       year="2025", degree="硕士")
    assert pdf_name(rec) == "2025_硕士_陆心怡_量子纠缠态检测_160315.pdf"
```

- [ ] **Step 2: 运行确认失败** — `.venv/bin/pytest tests/unit/test_paths.py -q`

- [ ] **Step 3: 实现** — XDG 用 `platformdirs.user_config_dir("sjtu-thesis")` / `user_data_dir`；截断按 UTF-8 字节循环削尾并 `rstrip()`；`work_dir` 返回 `out/".work"/paperid`。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: add XDG paths and filename sanitising"`

---

### Task 4: HTTP 客户端

**Files:**
- Create: `sjtu_thesis/client.py`
- Test: `tests/unit/test_client.py`

**Interfaces:**
- Consumes: `errors`。
- Produces:
  - `Client(sess: requests.Session, *, min_interval: float = 0.12, refresh: Callable[[], bool] | None = None, sleep=time.sleep)`。
  - `Client.get_html(url: str) -> str`：跟随跳转；识别 302→jaccount、`不能打开`、空结果页；命中 `AuthRequired` 时若 `refresh` 返回 True 则**重试一次**。
  - `Client.get_image(url: str, referer: str) -> bytes`：校验 JPEG 魔数与长度；404 → `ImageNotReady`；`不能打开` → `CampusNetworkRequired`；非 JPEG 200 → `IntegrityError`。
  - `is_empty_result(html: str) -> bool`（含 `共 0 条记录`）。

- [ ] **Step 1: 写失败测试**

```python
class FakeResp:
    def __init__(self, status=200, body=b"", url="http://thesis.lib.sjtu.edu.cn/sub.asp", history=()):
        self.status_code = status; self.content = body; self.url = url; self.history = list(history)
        self.headers = {}


class FakeSession:
    def __init__(self, responses): self.responses = list(responses); self.calls = 0
    def get(self, url, **kw): self.calls += 1; return self.responses.pop(0)


def test_image_rejects_campus_network_stub():
    from sjtu_thesis.client import Client
    from sjtu_thesis.errors import CampusNetworkRequired
    stub = "<script type='text/javascript'>alert('不能打开！');window.close();</script>".encode()
    c = Client(FakeSession([FakeResp(200, stub)]))
    with pytest.raises(CampusNetworkRequired):
        c.get_image("http://thesis.lib.sjtu.edu.cn:8443/read/store/x/P01_00001.jpg", "http://ref")


def test_not_ready_image_raises():
    from sjtu_thesis.client import Client
    from sjtu_thesis.errors import ImageNotReady
    c = Client(FakeSession([FakeResp(404, b"")]))
    with pytest.raises(ImageNotReady):
        c.get_image("http://x/P01_00002.jpg", "http://ref")


def test_auth_required_triggers_one_refresh_retry():
    from sjtu_thesis.client import Client
    login = FakeResp(200, b"<title>上海交通大学统一身份认证</title>",
                     url="https://jaccount.sjtu.edu.cn/jaccount/jalogin")
    ok = FakeResp(200, "<html><table><tr><td>1</td></tr></table>共 3 条记录</html>".encode())
    refreshed = []
    c = Client(FakeSession([login, ok]), refresh=lambda: refreshed.append(1) or True)
    html = c.get_html("http://thesis.lib.sjtu.edu.cn/sub.asp?page=1")
    assert "条记录" in html
    assert refreshed == [1]


def test_empty_result_is_not_auth_failure():
    from sjtu_thesis.client import is_empty_result
    assert is_empty_result("<html>共 0 条记录</html>") is True
    assert is_empty_result("<html>没有这句话</html>") is False
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — `_request` 里维护单调时钟做限速（`sleep` 注入便于测试）；`get_html` 先判 `resp.history` 或 `resp.url` 含 `jaccount` → `AuthRequired`；再判 `不能打开` → `CampusNetworkRequired`；解码用 `resp.content.decode("utf-8", "replace")`。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: add HTTP client with auth/campus/encoding classification"`

---

### Task 5: 二维码渲染与会话存取

**Files:**
- Create: `sjtu_thesis/auth.py`
- Test: `tests/unit/test_auth.py`, `tests/fixtures/qr.png`（从 `/tmp/sjtu_spike/qr1.png` 复制）

**Interfaces:**
- Produces：
  - `@dataclass SessionState(cookies: list[dict], saved_at: str, source: str = "qr")`，`to_dict()/from_dict()`。
  - `AuthStore(path: Path).load() -> SessionState | None`、`.save(state)`（`chmod 0600`）、`.remove()`。
  - `qr_ascii(png: bytes) -> str`：zxing 解码 URL → `segno` 按整数倍重绘 → 半块字符；解码失败抛 `ValueError`。
  - `state_to_session(state) -> requests.Session`（`trust_env=True`，逐条 `cookies.set`）。

- [ ] **Step 1: 写失败测试**

```python
def test_qr_ascii_roundtrip_from_fixture():
    from pathlib import Path
    from sjtu_thesis.auth import qr_ascii
    art = qr_ascii(Path("tests/fixtures/qr.png").read_bytes())
    assert "█" in art or "▀" in art
    rows = [r for r in art.splitlines() if r.strip()]
    assert len(rows) >= 10


def test_session_state_roundtrip_and_permissions(tmp_path):
    from sjtu_thesis.auth import AuthStore, SessionState
    store = AuthStore(tmp_path / "session.json")
    store.save(SessionState(cookies=[{"name": "a", "value": "b", "domain": ".sjtu.edu.cn"}],
                            saved_at="2026-11-26T00:00:00"))
    assert store.load().cookies[0]["name"] == "a"
    assert (tmp_path / "session.json").stat().st_mode & 0o777 == 0o600
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — `zxingcpp.read_barcode(Image.open(BytesIO(png)))` 取 `.text`；用 `segno.make(text, error="m")` 取 `qr.matrix`，按每模块 1 字符、两行一字符行输出。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: add QR terminal rendering and session store"`

---

### Task 6: 登录与静默刷新

**Files:**
- Modify: `sjtu_thesis/auth.py`
- Test: `tests/live/test_login.py`（`pytest.mark.live`，`SJTU_LIVE=1` 才跑）

**Interfaces:**
- Produces：
  - `login(timeout: float = 300.0, on_qr: Callable[[str], None] | None = None) -> SessionState`
  - `refresh(state: SessionState, timeout: float = 60.0) -> SessionState | None`（失败返回 None）
- 行为：Playwright headless 打开 `http://thesis.lib.sjtu.edu.cn/`；`#qr-img` 的 `src` 变化时回调 `on_qr(qr_ascii(png))`；落到 `thesis.lib.sjtu.edu.cn` 且检索页有数据表即成功；`storage_state` → 转 `SessionState`。
- `refresh` 额外把候选状态回灌并验证：访问检索 URL，页面含 `<table>` 才返回新状态。

- [ ] **Step 1: 写 live 测试**

```python
@pytest.mark.live
def test_refresh_with_saved_state_is_noop_or_new_state(tmp_path):
    from sjtu_thesis.auth import AuthStore, refresh
    state = AuthStore(Path.home() / ".config" / "sjtu-thesis" / "session.json").load()
    if state is None:
        pytest.skip("no saved session")
    fresh = refresh(state)
    assert fresh is None or isinstance(fresh, str) is False
```

- [ ] **Step 2: 运行 live 测试确认当前为 skip**

Run: `.venv/bin/pytest tests/live/test_login.py -q -m live`
Expected: `1 skipped`（未登录时无 session，属预期；登录后该用例应 PASS）。

- [ ] **Step 3: 实现** — 复用 Task 5 的 `qr_ascii`；`context.storage_state()` 的 `cookies` 直接转为 `SessionState.cookies`；`on_qr` 默认打印到 stdout 并写出 `~/.cache/sjtu-thesis/qr.png` 路径。

- [ ] **Step 4: 人工验证一次** — `.venv/bin/sjtu-thesis login`（Task 7 完成后），手机扫码，确认写入 `session.json`。

- [ ] **Step 5: 提交** — `git commit -m "feat: add JAccount QR login and silent refresh"`

---

### Task 7: CLI 骨架与 login 命令

**Files:**
- Create: `sjtu_thesis/cli/app.py`, `sjtu_thesis/cli/login.py`, `sjtu_thesis/cli/deps.py`
- Test: `tests/unit/test_cli_smoke.py`

**Interfaces:**
- Produces：`main()`（`typer.Typer` 根应用，注册子命令组）；常量 `EXIT_OK=0, EXIT_FAIL=1, EXIT_AMBIGUOUS=2, EXIT_AUTH=3, EXIT_CAMPUS=4`；`handle_errors()` 上下文管理器把异常映射到退出码与中文提示。
- `cli/deps.py` 提供后续命令共用的两个工厂；**各命令模块统一写 `from .deps import make_client, open_store`**，测试就 monkeypatch 该命令模块上的同名属性（`monkeypatch.setattr(search_mod, "make_client", ...)`）：
  - `open_store() -> Store`（`store.Store(library_path())`，已 `migrate()`）
  - `make_client() -> Client`（读 `AuthStore(session_path())`；无 session 抛 `AuthRequired`；注入 `refresh=lambda: auth.refresh(...) is not None`）
- `CliRunner` 可直接 `runner.invoke(main, ["--help"])`。

- [ ] **Step 1: 写失败测试**

```python
def test_help_lists_login_and_search():
    from typer.testing import CliRunner
    from sjtu_thesis.cli.app import main
    res = CliRunner().invoke(main, ["--help"])
    assert res.exit_code == 0
    assert "login" in res.stdout and "search" in res.stdout


def test_auth_error_maps_to_exit_code_3():
    from sjtu_thesis.cli.app import handle_errors, EXIT_AUTH
    from sjtu_thesis.errors import AuthRequired
    with pytest.raises(SystemExit) as e:
        with handle_errors():
            raise AuthRequired("需要登录")
    assert e.value.code == EXIT_AUTH
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — `handle_errors` 用 `contextlib.contextmanager`，按异常类型给退出码：`AuthRequired→3`、`CampusNetworkRequired→4`、`AmbiguousTitle→2`、其余 `SjtuThesisError/Exception→1`；`typer.echo(str(e), err=True)`；`main` 用 `typer.Typer(no_args_is_help=True)`。`deps.py` 在本任务写全 `open_store()` 与 `make_client()`（`client` 与 `auth` 已在 Task 4/5 就绪）。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: add CLI skeleton and exit-code mapping"`

---

### Task 8: 检索解析

**Files:**
- Create: `sjtu_thesis/search.py`, `tests/fixtures/search.html`（脱敏后复制 `/tmp/sjtu_spike/search.html`，把 `sid=`/`returl=` 等参数替换为 `<REDACTED>`）
- Test: `tests/unit/test_search.py`

**Interfaces:**
- Produces：
  - `FIELDS = {"topic": "topic", "title": "title", "keyword": "keyword", "author": "author", "department": "department", "subject": "subject", "mentor": "teacher", "year": "year"}`（CLI 名 → 站点 token）
  - `build_url(content: str, by: str = "topic", degree: str = "both", sort: str = "year", page: int = 1) -> str`
  - `parse_results(html: str) -> list[ThesisRecord]`、`parse_total(html: str) -> int`、`parse_last_page(html: str) -> int`

- [ ] **Step 1: 写失败测试**

```python
def test_parse_results_skips_header_and_marks_embargoed():
    from pathlib import Path
    from sjtu_thesis.search import parse_results
    recs = parse_results(Path("tests/fixtures/search.html").read_text("utf-8"))
    assert len(recs) == 20
    assert recs[0].paperid and recs[0].title_zh
    assert any(not r.has_fulltext for r in recs)      # 夹具里含"论文保密"行


def test_parse_total_and_last_page():
    from pathlib import Path
    from sjtu_thesis.search import parse_total, parse_last_page
    html = Path("tests/fixtures/search.html").read_text("utf-8")
    assert parse_total(html) == 2027
    assert parse_last_page(html) == 102


def test_mentor_maps_to_teacher_token():
    from sjtu_thesis.search import build_url
    assert "choose_key=teacher" in build_url("张三", by="mentor")


def test_empty_result_page_yields_no_records():
    from sjtu_thesis.search import parse_results
    assert parse_results("<html>共 0 条记录</html>") == []
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — 行选择：`tr` 且恰好 9 个 `td`；跳过首格为 `序号`；`paperid` 从 `a[href*=paper_link.asp]` 提取（无则 `has_fulltext=False` 且 `paperid` 从 `sub2.asp?paperid=` 提取）；`parse_last_page` 取 `div.pagination` 内 `page=(\d+)` 最大值，缺省 1。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: parse search results and build query URLs"`

---

### Task 9: 详情解析

**Files:**
- Create: `sjtu_thesis/detail.py`, `tests/fixtures/detail.html`（脱敏后复制 `/tmp/sjtu_spike/detail_sub2.html`）
- Test: `tests/unit/test_detail.py`

**Interfaces:**
- Produces：`parse_detail(html: str) -> dict`（键：`title_zh,title_en,keywords,abstract,author,department,major,mentor,degree,year,link_type`）；`enrich(rec: ThesisRecord, html: str) -> ThesisRecord`。

- [ ] **Step 1: 写失败测试**

```python
def test_abstract_is_the_cell_before_the_label():
    from pathlib import Path
    from sjtu_thesis.detail import parse_detail
    d = parse_detail(Path("tests/fixtures/detail.html").read_text("utf-8"))
    assert len(d["abstract"]) > 100
    assert d["abstract"].startswith("随着社会")
    assert d["keywords"] and "，" in d["keywords"]


def test_link_type_recovered_from_detail():
    from pathlib import Path
    from sjtu_thesis.detail import parse_detail
    d = parse_detail(Path("tests/fixtures/detail.html").read_text("utf-8"))
    assert d["link_type"] == "yanjiu"


def test_enrich_keeps_search_fields_when_detail_missing():
    from sjtu_thesis.detail import enrich
    from sjtu_thesis.models import ThesisRecord
    rec = ThesisRecord(paperid="1", title_zh="T", author="A", year="2025", degree="硕士", mentor="M")
    out = enrich(rec, "<html></html>")
    assert out.mentor == "M" and out.paperid == "1"
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — 标签匹配 `td` 文本以 `：` 结尾；摘要取标签行**前一个**含长文本的 `td`；`link_type` 从 `a[href*=paper_link.asp]` 的 `link_type=` 提取。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: parse thesis detail page including abstract"`

---

### Task 10: 本地库 schema 与元数据写入

**Files:**
- Create: `sjtu_thesis/store.py`
- Test: `tests/unit/test_store.py`

**Interfaces:**
- Produces：`Store(path: Path | str)`；`migrate()`；`upsert_thesis(rec)`；`get_thesis(paperid) -> ThesisRecord | None`；`by_title(title) -> list[ThesisRecord]`；`set_download(paperid, **fields)`（白名单键：`status,attempts,pages_total,pages_done,missing_pages,incomplete,fid,store_prefix,pdf_path,sha256,bytes,last_error`）；`get_download(paperid) -> dict | None`；`list_downloads(status=None, limit=50) -> list[dict]`；`stats() -> dict`。
- Schema 按 spec §5.8（含 `missing_pages TEXT`、`incomplete INTEGER DEFAULT 0`、`tokenize='trigram'`）。

- [ ] **Step 1: 写失败测试**

```python
def test_upsert_is_idempotent_and_keeps_download_state(tmp_path):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    rec = ThesisRecord(paperid="1", title_zh="题名", author="作者", year="2025", degree="硕士")
    s.upsert_thesis(rec); s.set_download("1", status="done", pages_total=10)
    s.upsert_thesis(rec)
    assert s.get_download("1")["status"] == "done"
    assert s.stats()["theses"] == 1


def test_by_title_is_exact_after_normalisation(tmp_path):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    s.upsert_thesis(ThesisRecord(paperid="1", title_zh="基于 机器学习的 方法", author="A", year="2025", degree="硕士"))
    s.upsert_thesis(ThesisRecord(paperid="2", title_zh="另一种方法", author="B", year="2025", degree="硕士"))
    hits = s.by_title("基于机器学习的方法")
    assert [h.paperid for h in hits] == ["1"]
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — 连接 `sqlite3.connect(path)`，`PRAGMA journal_mode=WAL`；`by_title` 归一化（去空白与全角标点）后比较归一化列（额外存 `title_norm` 列并在 upsert 时计算）。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: add SQLite store with thesis and download state"`

---

### Task 11: search / info 命令

**Files:**
- Create: `sjtu_thesis/cli/search.py`, `sjtu_thesis/cli/info.py`
- Modify: `sjtu_thesis/cli/app.py`
- Test: `tests/unit/test_cli_search.py`

**Interfaces:**
- Consumes：`search.build_url/parse_results/parse_total/parse_last_page`、`detail.parse_detail`、`store.Store`、`client.Client`、`auth.AuthStore`。
- Produces：`sjtu-thesis search QUERY [--by] [--degree] [--sort] [--page] [--max-pages] [--save] [--json|--csv]`；`sjtu-thesis info PAPERID [--json]`。

- [ ] **Step 1: 写失败测试**（用 monkeypatch 注入假 Client，勿联网）

```python
def test_search_json_output(tmp_path, monkeypatch):
    from pathlib import Path
    from typer.testing import CliRunner
    from sjtu_thesis.cli import search as search_mod
    from sjtu_thesis.cli.app import main
    html = Path("tests/fixtures/search.html").read_text("utf-8")
    monkeypatch.setattr(search_mod, "make_client", lambda: type("C", (), {"get_html": lambda self, u: html})())
    res = CliRunner().invoke(main, ["search", "机器学习", "--json"])
    assert res.exit_code == 0
    import json; data = json.loads(res.stdout)
    assert len(data) == 20 and data[0]["paperid"]


def test_info_prints_metadata_from_store(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    from sjtu_thesis.cli import info as info_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    s.upsert_thesis(ThesisRecord("160315", "量子纠缠态检测", "陆心怡", "2025", "硕士", mentor="张小群"))
    monkeypatch.setattr(info_mod, "open_store", lambda: s)
    monkeypatch.setattr(info_mod, "make_client", lambda: type("C", (), {"get_html": lambda self, u: "<html></html>"})())
    res = CliRunner().invoke(main, ["info", "160315"])
    assert res.exit_code == 0 and "陆心怡" in res.stdout
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — `make_client()` 在 `search.py` 里构造 `Client(state_to_session(AuthStore(session_path()).load()))`，无 session 时抛 `AuthRequired`；表格用 `rich.table.Table`；`--save` 写库。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: add search and info commands"`

---

### Task 12: 阅读器解析（fid 与隐藏域）

**Files:**
- Create: `sjtu_thesis/reader.py`, `tests/fixtures/reader.html`（脱敏后复制 `/tmp/sjtu_spike/reader.html`，把 `sm_img_url` 的值改成 `__PREFIX__`、`fid` 的值改成 `__FID__`——不要用 `<PREFIX>` 这类尖括号，会破坏 HTML 解析）
- Test: `tests/unit/test_reader.py`

**Interfaces:**
- Consumes: `client.Client.get_html`。
- Produces：`READER_BASE = "http://thesis.lib.sjtu.edu.cn:8443/read/"`；`resolve_fid(client, paperid: str, link_type: str = "yanjiu") -> str`；`open_reader(client, fid: str) -> ReadSession`；`image_url(prefix: str, page: int) -> str`。

- [ ] **Step 1: 写失败测试**

```python
def test_open_reader_parses_hidden_inputs():
    from pathlib import Path
    from sjtu_thesis.reader import parse_reader
    rs = parse_reader(Path("tests/fixtures/reader.html").read_text("utf-8"))
    assert rs.page_total == 161
    assert (rs.page_width, rs.page_height) == (1000, 1414)
    assert rs.store_prefix == "__PREFIX__"


def test_null_prefix_is_resolve_error():
    from sjtu_thesis.reader import parse_reader
    from sjtu_thesis.errors import ResolveError
    html = '<input type="hidden" value="null" id="sm_img_url"><input type="hidden" value="161" id="endpage">'
    with pytest.raises(ResolveError):
        parse_reader(html)


def test_image_url_pads_to_five_digits():
    from sjtu_thesis.reader import image_url
    assert image_url("p", 7).endswith("/store/p/P01_00007.jpg")
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — 用 `lxml.html` 取 `//input[@id=...]/@value`（不要正则）；`resolve_fid` 手动跟随至多 8 次 302 并从 Location 提取 `fid=`。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: resolve fid and parse reader session"`

---

### Task 13: 图片就绪轮询与校验

**Files:**
- Create: `sjtu_thesis/images.py`
- Test: `tests/unit/test_images.py`

**Interfaces:**
- Consumes: `client.Client.get_image`、`errors.ImageNotReady/CampusNetworkRequired/IntegrityError`。
- Produces：`validate_jpeg(data: bytes) -> bool`（魔数 `FF D8`、长度 >5000、`PIL.Image.verify()` 通过）；`class PageFetcher(client, read: ReadSession, workdir: Path, *, workers=2, timeout=120.0, retry_delay=3.0, sleep=time.sleep, clock=time.monotonic)`；`PageFetcher.ensure_all() -> tuple[list[int], list[int]]` 返回 `(ok_pages, missing_pages)`；已存在且校验通过的文件直接计为 ok。

- [ ] **Step 1: 写失败测试**

```python
class StubClient:
    """第 1 轮只给 3 页，第 2 轮给到 8 页，之后全给。"""
    def __init__(self, total, rounds=(3, 5, 99)):
        self.total, self.rounds, self.round = total, list(rounds), 0
    def get_image(self, url, referer):
        from sjtu_thesis.errors import ImageNotReady
        page = int(url.rsplit("_", 1)[1].split(".")[0])
        ready = max(self.rounds[min(self.round, len(self.rounds) - 1)], 0)
        if page > ready:
            raise ImageNotReady(str(page))
        return b"\xff\xd8" + b"\x00" * 6000


def test_ensure_all_polls_until_ready(tmp_path):
    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession
    rs = ReadSession(fid="f", store_prefix="p", page_total=8, page_width=1000, page_height=1414)
    stub = StubClient(total=8)
    calls = {"n": 0}
    def fake_sleep(_): 
        calls["n"] += 1; stub.round += 1
    pf = PageFetcher(stub, rs, tmp_path, workers=1, sleep=fake_sleep)
    ok, missing = pf.ensure_all()
    assert missing == [] and len(ok) == 8
    assert calls["n"] >= 1


def test_ensure_all_times_out_and_reports_missing(tmp_path):
    from sjtu_thesis.images import PageFetcher
    from sjtu_thesis.models import ReadSession
    from sjtu_thesis.errors import ImageNotReady
    class Never:
        def get_image(self, url, referer): raise ImageNotReady("no")
    rs = ReadSession(fid="f", store_prefix="p", page_total=3, page_width=1000, page_height=1414)
    times = iter([0, 1, 2, 9999])
    pf = PageFetcher(Never(), rs, tmp_path, workers=1, timeout=10, sleep=lambda _: None,
                     clock=lambda: next(times, 9999))
    ok, missing = pf.ensure_all()
    assert ok == [] and missing == [1, 2, 3]
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — 主循环：并发取未完成页 → 收集失败 → 若仍有失败且未超时，`sleep(retry_delay)` 后重试（延迟按 3→6→10 递增封顶）；每页写 `{workdir}/P01_{n:05d}.jpg`（先 `.part` 再 `os.replace`）。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: poll and download page images with resume"`

---

### Task 14: PDF 合成

**Files:**
- Create: `sjtu_thesis/assemble.py`
- Test: `tests/unit/test_assemble.py`

**Interfaces:**
- Produces：`@dataclass PDFResult(path: Path, pages: int, bytes: int, missing: list[int])`；`build_pdf(pages_dir: Path, out_path: Path, *, read: ReadSession, meta: dict, allow_placeholders: bool = False) -> PDFResult`。缺页且不允许占位 → `IncompleteThesis(missing=...)`；允许 → 插入白底 "PAGE n UNAVAILABLE" 页并在 `PDFResult.missing` 返回。写入先 `*.pdf.tmp` 再 `os.replace`。

- [ ] **Step 1: 写失败测试**

```python
def _write_pages(tmp_path, n, size=(200, 283)):
    from PIL import Image
    for i in range(1, n + 1):
        Image.new("RGB", size, "white").save(tmp_path / f"P01_{i:05d}.jpg", "JPEG")


def test_complete_build_sets_metadata(tmp_path):
    from sjtu_thesis.assemble import build_pdf
    from sjtu_thesis.models import ReadSession
    pages = tmp_path / "work"; pages.mkdir(); _write_pages(pages, 3)
    rs = ReadSession("f", "p", 3, 200, 283)
    res = build_pdf(pages, tmp_path / "out.pdf", read=rs,
                    meta={"title": "题名", "author": "作者", "subject": "2025 硕士", "keywords": "导师"})
    import pymupdf
    assert res.pages == 3 and res.missing == []
    with pymupdf.open(res.path) as doc:
        assert doc.page_count == 3 and doc.metadata["title"] == "题名"


def test_missing_pages_refuse_without_flag(tmp_path):
    from sjtu_thesis.assemble import build_pdf
    from sjtu_thesis.errors import IncompleteThesis
    from sjtu_thesis.models import ReadSession
    pages = tmp_path / "work"; pages.mkdir(); _write_pages(pages, 2)
    rs = ReadSession("f", "p", 4, 200, 283)
    with pytest.raises(IncompleteThesis) as e:
        build_pdf(pages, tmp_path / "out.pdf", read=rs, meta={})
    assert e.value.missing == [3, 4]


def test_placeholders_keep_page_count_and_report_missing(tmp_path):
    from sjtu_thesis.assemble import build_pdf
    from sjtu_thesis.models import ReadSession
    pages = tmp_path / "work"; pages.mkdir(); _write_pages(pages, 2)
    rs = ReadSession("f", "p", 4, 200, 283)
    res = build_pdf(pages, tmp_path / "out.pdf", read=rs, meta={}, allow_placeholders=True)
    assert res.pages == 4 and res.missing == [3, 4]
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — `import pymupdf`（1.24+ 提供；若 `ImportError` 回退 `import fitz as pymupdf`）；每页 `doc.new_page(width, height)` + `page.insert_image(page.rect, filename=...)`；占位页用 PIL 生成。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: assemble page images into PDF"`

---

### Task 15: 单篇下载编排

**Files:**
- Create: `sjtu_thesis/download.py`
- Test: `tests/unit/test_download.py`

**Interfaces:**
- Produces：`@dataclass DownloadOptions(out_dir: Path, jobs: int = 2, page_workers: int = 2, page_timeout: float = 120.0, force: bool = False, keep_images: bool = False, allow_placeholders: bool = False)`；`download_one(client, store, rec: ThesisRecord, opts) -> dict`（键：`paperid,status,pdf_path,pages,missing,error`）。
- 状态机：`pending → resolving → downloading → assembling → done`；任何异常写 `failed` + `last_error`，`Embargoed` 写 `embargoed`。已 `done` 且文件存在且非 `--force` → 跳过。

- [ ] **Step 1: 写失败测试**

```python
def test_embargoed_paper_is_recorded_not_raised(tmp_path):
    from sjtu_thesis.download import DownloadOptions, download_one
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    rec = ThesisRecord("1", "T", "A", "2025", "硕士", has_fulltext=False)
    out = download_one(client=None, store=s, rec=rec, opts=DownloadOptions(out_dir=tmp_path))
    assert out["status"] == "embargoed"
    assert s.get_download("1")["status"] == "embargoed"


def test_skip_when_done_and_file_exists(tmp_path):
    from sjtu_thesis.download import DownloadOptions, download_one
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    rec = ThesisRecord("2", "T", "A", "2025", "硕士")
    pdf = tmp_path / "x.pdf"; pdf.write_bytes(b"%PDF-1.7")
    s.upsert_thesis(rec); s.set_download("2", status="done", pdf_path=str(pdf))
    out = download_one(client=None, store=s, rec=rec, opts=DownloadOptions(out_dir=tmp_path))
    assert out["status"] == "done" and out["pdf_path"] == str(pdf)
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — 主体：`link_type = rec.link_type or parse_detail(...)["link_type"]`；`fid = resolve_fid(...)`；`rs = open_reader(...)`；`PageFetcher(...).ensure_all()`；`build_pdf(...)`；算 `sha256` 后 `set_download(status="done", ...)`；`keep_images=False` 时删 `work_dir`。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: orchestrate single-thesis download with resume"`

---

### Task 16: download 命令（含按标题解析）

**Files:**
- Create: `sjtu_thesis/cli/download.py`
- Modify: `sjtu_thesis/cli/app.py`
- Test: `tests/unit/test_cli_download.py`

**Interfaces:**
- Consumes：`download.download_one`、`store.by_title`、`search.parse_results`。
- Produces：`sjtu-thesis download [PAPERID...] [--title TEXT] [--out DIR] [--jobs] [--page-workers] [--page-timeout] [--force] [--keep-images] [--allow-placeholders]`。
- 标题规则：唯一命中→下载；多条→打印候选（题名/作者/年份/paperid）并 `SystemExit(EXIT_AMBIGUOUS)`；零命中→先用该词检索提示近似结果，`SystemExit(EXIT_FAIL)`。

- [ ] **Step 1: 写失败测试**

```python
def test_ambiguous_title_exits_2(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    from sjtu_thesis.cli import download as dl
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    for p in ("1", "2"):
        s.upsert_thesis(ThesisRecord(p, "同名论文", "A", "2025", "硕士"))
    monkeypatch.setattr(dl, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["download", "--title", "同名论文"])
    assert res.exit_code == 2
    assert "1" in res.stdout and "2" in res.stdout
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — 解析候选后再调 `download_one`；多篇用 `ThreadPoolExecutor(max_workers=opts.jobs)`；`--dry-run` 仅打印计划。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: add download command with strict title resolution"`

---

### Task 17: 批量元数据采集

**Files:**
- Create: `sjtu_thesis/batch.py`, `sjtu_thesis/cli/batch.py`
- Modify: `sjtu_thesis/cli/app.py`
- Test: `tests/unit/test_batch.py`

**Interfaces:**
- Produces：`harvest(client, store, query: str, *, by="topic", degree="both", sort="year", max_pages: int | None = 1, all_pages: bool = False, with_detail: bool = True, on_progress=None) -> dict`（键 `scanned, saved, embargoed, pages`）；`sjtu-thesis batch harvest QUERY [--by] [--max-pages] [--all] [--no-detail] [--dry-run]`。
- 默认 `max_pages=1`；`--all` 时 `max_pages=None`。

- [ ] **Step 1: 写失败测试**

```python
def test_harvest_default_is_one_page(tmp_path):
    from pathlib import Path
    from sjtu_thesis.batch import harvest
    from sjtu_thesis.store import Store
    html = Path("tests/fixtures/search.html").read_text("utf-8")
    class C:
        def get_html(self, url):
            assert "page=1" in url
            return html
    s = Store(tmp_path / "lib.db"); s.migrate()
    stats = harvest(C(), s, "机器学习")
    assert stats["pages"] == 1 and stats["saved"] == 20


def test_harvest_all_follows_last_page(tmp_path, monkeypatch):
    from pathlib import Path
    from sjtu_thesis import batch
    from sjtu_thesis.store import Store
    html = Path("tests/fixtures/search.html").read_text("utf-8")
    seen = []
    class C:
        def get_html(self, url):
            seen.append(url); return html
    monkeypatch.setattr(batch, "parse_last_page", lambda h: 3)
    s = Store(tmp_path / "lib.db"); s.migrate()
    stats = batch.harvest(C(), s, "q", all_pages=True, with_detail=False, max_pages=None)
    assert len(seen) == 3 and stats["pages"] == 3
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — 逐页 `search.parse_results` → `upsert_thesis`（`with_detail` 时对每篇请求 `sub2.asp?paperid=` 并 `detail.enrich`）；`embargoed` 计数并 `set_download(status="embargoed")`。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: harvest thesis metadata in batches"`

---

### Task 18: 批量下载与重试

**Files:**
- Modify: `sjtu_thesis/cli/batch.py`, `sjtu_thesis/batch.py`
- Test: `tests/unit/test_batch_download.py`

**Interfaces:**
- Produces：`run_queue(client, store, *, opts, limit: int | None = None, on_result=None) -> dict`（`done, failed, skipped, embargoed`）；`sjtu-thesis batch download [--query|--ids-file|--status pending] [--jobs] [--dry-run]`；`sjtu-thesis batch retry [--status failed]`（把 `failed` 重置为 `pending`，返回条数）。
- 队列来源优先级：`--ids-file` > `--query`（先 harvest）> `--status`（默认 `pending`）。

- [ ] **Step 1: 写失败测试**

```python
def test_retry_resets_failed_to_pending(tmp_path):
    from sjtu_thesis.batch import retry_failed
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    s.upsert_thesis(ThesisRecord("1", "T", "A", "2025", "硕士"))
    s.set_download("1", status="failed", last_error="x")
    assert retry_failed(s) == 1
    assert s.get_download("1")["status"] == "pending"


def test_queue_runs_only_pending(tmp_path):
    from sjtu_thesis import batch
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    for p in ("1", "2"):
        s.upsert_thesis(ThesisRecord(p, "T", "A", "2025", "硕士"))
    s.set_download("1", status="done")
    s.set_download("2", status="pending")
    seen = []
    stats = batch.run_queue(client=None, store=s, opts=None,
                            on_result=lambda r: seen.append(r["paperid"]),
                            fake_download=lambda rec: {"paperid": rec.paperid, "status": "done"})
    assert seen == ["2"]
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — `run_queue` 接受可注入的 `fake_download`（测试用），默认走 `download.download_one`；篇级并发 `jobs`；实时 `rich` 进度。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: batch download queue and retry"`

---

### Task 19: 本地库检索（双通道）

**Files:**
- Modify: `sjtu_thesis/store.py`
- Test: `tests/unit/test_store_search.py`

**Interfaces:**
- Produces：`Store.search(q: str, limit: int = 20) -> list[ThesisRecord]`：`len(q.strip()) >= 3` 走 FTS5 `trigram` `MATCH '"q"'`，否则 `LIKE '%q%'` 限定 `title_zh,title_en,keywords,author,mentor`；结果按 `year DESC` 排序。

- [ ] **Step 1: 写失败测试**

```python
def _seed(tmp_path, rows):
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    for r in rows:
        s.upsert_thesis(ThesisRecord(**r))
    return s


def test_long_query_uses_trigram(tmp_path):
    s = _seed(tmp_path, [dict(paperid="1", title_zh="基于机器学习的方法研究", author="A", year="2025", degree="硕士"),
                         dict(paperid="2", title_zh="量子纠缠态检测", author="B", year="2024", degree="博士")])
    assert [r.paperid for r in s.search("机器学习")] == ["1"]


def test_short_query_falls_back_to_like(tmp_path):
    s = _seed(tmp_path, [dict(paperid="1", title_zh="基于机器学习的方法研究", author="A", year="2025", degree="硕士"),
                         dict(paperid="2", title_zh="量子纠缠态检测", author="B", year="2024", degree="博士")])
    assert [r.paperid for r in s.search("量子")] == ["2"]
    assert [r.paperid for r in s.search("数学")] == []
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — FTS 表用外部内容表并维护触发器（`AFTER INSERT/UPDATE/DELETE ON theses`）；`MATCH` 查询串加双引号转义。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: dual-channel Chinese search in local library"`

---

### Task 20: lib 命令（search/list/stats/verify）

**Files:**
- Create: `sjtu_thesis/cli/lib.py`
- Modify: `sjtu_thesis/cli/app.py`
- Test: `tests/unit/test_cli_lib.py`

**Interfaces:**
- Produces：`lib search QUERY [--limit] [--json]`；`lib list [--status] [--limit]`；`lib stats`；`lib verify [--fix]`。
- `lib verify` 逐条检查：文件存在、`sha256` 匹配、`page_count == pages_total`、`incomplete == 0` 且 `missing_pages` 为空——任一不满足即计为失败并打印原因；`--fix` 把这类记录状态改回 `pending`。

- [ ] **Step 1: 写失败测试**

```python
def test_verify_flags_incomplete_pdf(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    s.upsert_thesis(ThesisRecord("1", "T", "A", "2025", "硕士"))
    pdf = tmp_path / "a.pdf"; pdf.write_bytes(b"%PDF-1.7")
    s.set_download("1", status="done", pdf_path=str(pdf), pages_total=5, incomplete=1,
                   missing_pages="[3]")
    monkeypatch.setattr(lib_mod, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["lib", "verify"])
    assert res.exit_code == 1
    assert "1" in res.stdout and "缺页" in res.stdout
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — `verify` 用 `pymupdf.open` 取 `page_count`；`--json` 输出机器可读；表格用 `rich`。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: library search, list, stats and verify"`

---

### Task 21: lib export

**Files:**
- Modify: `sjtu_thesis/cli/lib.py`
- Test: `tests/unit/test_lib_export.py`

**Interfaces:**
- Produces：`lib export [--format csv|json|bibtex] [--out FILE] [--status done]`；列：`paperid,title_zh,title_en,author,mentor,degree,year,department,major,keywords,pdf_path,pages,pages_total,incomplete`。`--out` 缺省写 stdout。
- bibtex：`@mastersthesis`/`@phdthesis`（按 `degree` 判断），键 `sjtu{paperid}`，字段 `title/author/school={Shanghai Jiao Tong University}/year/type={硕士学位论文|博士学位论文}`。

- [ ] **Step 1: 写失败测试**

```python
def test_export_csv_has_header_and_row(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    s.upsert_thesis(ThesisRecord("1", "题名", "作者", "2025", "硕士", mentor="导师"))
    monkeypatch.setattr(lib_mod, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["lib", "export", "--format", "csv"])
    assert res.exit_code == 0
    lines = res.stdout.strip().splitlines()
    assert lines[0].startswith("paperid,") and "导师" in lines[0]


def test_export_bibtex_uses_degree(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    from sjtu_thesis.cli import lib as lib_mod
    from sjtu_thesis.cli.app import main
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.store import Store
    s = Store(tmp_path / "lib.db"); s.migrate()
    s.upsert_thesis(ThesisRecord("1", "题名", "作者", "2025", "硕士", mentor="导师"))
    s.upsert_thesis(ThesisRecord("2", "博士题名", "作者乙", "2024", "博士"))
    monkeypatch.setattr(lib_mod, "open_store", lambda: s)
    res = CliRunner().invoke(main, ["lib", "export", "--format", "bibtex"])
    assert "@mastersthesis{sjtu1" in res.stdout and "@phdthesis{sjtu2" in res.stdout
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — `csv.DictWriter`（`utf-8-sig` 便于 Excel）；JSON 用 `ensure_ascii=False`；bibtex 按 `degree` 选条目类型并转义 `{}`。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: export library metadata"`

---

### Task 22: doctor

**Files:**
- Create: `sjtu_thesis/cli/doctor.py`
- Modify: `sjtu_thesis/cli/app.py`
- Test: `tests/unit/test_doctor.py`

**Interfaces:**
- Produces：`run_checks(client_factory) -> list[Check]`（`Check(name, ok, detail, hint)`）；`sjtu-thesis doctor` 逐项打印，任一失败退出码 1（`AuthRequired` → 3，`CampusNetworkRequired` → 4）。
- 检查项：代理环境变量、主站可达（检索页含 `共 \d+ 条记录`）、会话有效、`:8443` 用一篇固定 `paperid` 探第一页图片。

- [ ] **Step 1: 写失败测试**

```python
def test_doctor_reports_campus_network_hint():
    from sjtu_thesis.cli.doctor import run_checks
    from sjtu_thesis.errors import CampusNetworkRequired
    class C:
        def get_html(self, url): return "<html>共 5 条记录</html>"
        def get_image(self, url, referer): raise CampusNetworkRequired("需要校内网络")
    checks = run_checks(lambda: C(), probe_paperid="160315")
    by_name = {c.name: c for c in checks}
    assert by_name["image"].ok is False
    assert "VPN" in by_name["image"].hint or "代理" in by_name["image"].hint
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现** — 每项 catch 对应异常并给 `hint`；`probe_paperid` 默认 `160315`（实测可用）。

- [ ] **Step 4: 运行确认通过**

- [ ] **Step 5: 提交** — `git commit -m "feat: add doctor diagnostics"`

---

### Task 23: 打包、README 与端到端验收

**Files:**
- Modify: `pyproject.toml`, `README.md`
- Test: `tests/live/test_e2e.py`

**Interfaces:**
- Produces：可 `pipx install .` 的发行包；README 覆盖：安装、`login`、`search`、`download`、`batch`、`lib`、`doctor`、常见故障（无校内网络 / 会话过期 / 缺页）。

- [ ] **Step 1: 写 live 端到端测试**

```python
@pytest.mark.live
def test_single_thesis_end_to_end(tmp_path):
    from sjtu_thesis.auth import AuthStore, state_to_session
    from sjtu_thesis.client import Client
    from sjtu_thesis.download import DownloadOptions, download_one
    from sjtu_thesis.models import ThesisRecord
    from sjtu_thesis.paths import session_path
    from sjtu_thesis.store import Store
    state = AuthStore(session_path()).load()
    if state is None:
        pytest.skip("no session; run `sjtu-thesis login`")
    s = Store(tmp_path / "lib.db"); s.migrate()
    rec = ThesisRecord("160315", "基于异常检测算法的量子纠缠态检测", "陆心怡", "2025", "硕士")
    out = download_one(Client(state_to_session(state)), s, rec,
                       DownloadOptions(out_dir=tmp_path, page_workers=2))
    assert out["status"] == "done"
    import pymupdf
    with pymupdf.open(out["pdf_path"]) as doc:
        assert doc.page_count == s.get_download("160315")["pages_total"]
        assert len(doc[0].get_pixmap(dpi=40).samples) > 0
```

- [ ] **Step 2: 跑 live 验收** — `SJTU_LIVE=1 .venv/bin/pytest tests/live -m live -v`；若无会话先 `sjtu-thesis login`。
Expected: PASS（页数等于 `endpage`，首页非空白）。

- [ ] **Step 3: 打包验证** — `uv build && pipx install --force dist/*.whl && sjtu-thesis --help`。Expected: 帮助里能看到全部子命令。

- [ ] **Step 4: 全量单测 + lint** — `.venv/bin/pytest -q && .venv/bin/ruff check . && .venv/bin/mypy sjtu_thesis`。Expected: 全绿（mypy 允许 `--ignore-missing-imports`）。

- [ ] **Step 5: 提交** — `git commit -m "docs: add README and end-to-end verification"`

---

## 自检记录

- **Spec 覆盖**：登录/刷新（T5,T6）、检索（T8,T11）、详情（T9）、阅读器（T12）、取图轮询（T13）、PDF（T14）、续传状态机（T15）、批量（T17,T18）、本地库（T10,T19,T20,T21）、doctor（T22）、失败语义（T2,T4,T13,T14,T15）、测试策略（T1 fixtures + T23 live）。
- **接口一致性**：`ThesisRecord` 字段在 T2 定义，T8/T9/T10/T15 均按同名使用；`ReadSession` 在 T2 定义、T12 产出、T13/T14 消费；`PageFetcher.ensure_all` 返回 `(ok, missing)` 在 T13 定义、T15 消费。
- **Review Focus 对应测试**：①会话过期 → T4 `test_auth_required_triggers_one_refresh_retry`；②图片未生成 → T13 `test_ensure_all_polls_until_ready` / `test_ensure_all_times_out_and_reports_missing`；③同名论文 → T16 `test_ambiguous_title_exits_2`；④异常页面 → T8 `test_empty_result_page_yields_no_records`、T12 `test_null_prefix_is_resolve_error`、T8 embargoed 断言；⑤无校园网 → T4 `test_image_rejects_campus_network_stub`、T22 `test_doctor_reports_campus_network_hint`。
