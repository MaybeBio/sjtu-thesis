# SJTU 学位论文 CLI（sjtu-thesis）设计文档

- 日期：2026-11-26
- 状态：待评审
- 参考实现：`SJTU_Thesis_Crawler/`（olixu, 2021，已失效）、`SJTU_ThesisCrawler_2026/`（Lyujx, 2026，仅单篇）

## 1. 意图与为什么

* 目标站点：`http://thesis.lib.sjtu.edu.cn/`，收录交大硕博学位论文的在线阅读系统。
* 现存痛点：加载慢、无法离线、移动端体验差。
* 2021 版用纯 `requests` + 固定 XPath，站点改版后失效；2026 版改用 Selenium + performance log 抓图片，但依赖"校内 IP 免登录"、固定 500 页上限、无续传/校验、只能按标题单篇。
* 本项目要做的是：把"登录 → 检索 → 定位正文 → 抓图 → 合成 PDF"这条链路做快、做稳、可续传、可批量，并以 CLI 形式提供；再在其上叠元数据采集与本地库管理。离线 PDF 是最终价值载体（手机/平板随时读）。

## 2. 目标 / 非目标 / 反目标

### 目标
1. 一次扫码登录，会话可复用、可静默刷新。
2. 单篇下载：给定 `paperid` 或标题，稳定产出完整 PDF；支持断点续传、失败重试、完整性校验。
3. 检索：按主题/题名/关键词/作者/院系/专业/导师/年份检索，支持分页、学位筛选、排序，输出表格/JSON/CSV。
4. 批量：把检索结果或 ID 列表批量采元数据入库，再批量下载。
5. 本地库：SQLite 索引 + 全文检索（题名/作者/关键词/摘要），可查看状态、校验文件、导出清单。
6. 明确的失败语义：每种失败都有可操作的错误信息，绝不静默跳过。

### 非目标（v1 不做）
* 不做 PDF → Markdown / OCR（v2 单独设计）。
* 不做移动端 Web 阅读器或局域网服务（v3 候选）。
* 不做全量镜像或再分发。
* 不绕过保密论文限制——"论文保密"就是不提供，直接记录并跳过。
* 不实现站点自带的"下载到小麦阅读器"通道。

### 反目标（做到这些就算失败）
* 缺页却生成"看起来完整"的 PDF 而不告知。
* 保存 jAccount 账号密码。
* 用固定页数上限（如 500）判断是否下完。
* 高并发把站点打挂或触发封禁。
* 静默重试到用户以为卡死（必须有进度与超时）。

## 3. 约束（2026-11-26 实测）

| # | 约束 | 依据 |
|---|---|---|
| C1 | 主站全部页面需 JAccount 登录，未登录 302 到 SSO | 首页/检索页均 302 到 `jaccount.sjtu.edu.cn/jaccount/jalogin` |
| C2 | **正文图片要求校内网络** | 同 cookie 同 headers：直连返回 82 字节 `不能打开` 脚本页；走 `http_proxy`（校园 VPN）才返回真 JPEG |
| C3 | 图片**异步生成**，`endpage` 只是总页数 | 新论文首次打开阅读器仅 3 页就绪，6s→22 页，17s→62 页全齐；404 属常态 |
| C4 | 响应头不带 charset | `Content-Type: text/html`，`requests` 退回 ISO-8859-1，须强制 UTF-8 |
| C5 | 页面是图片，无文字层 | `get_text()` 返回 0 字符 → v2 必须 OCR |
| C6 | 保密论文无正文入口 | 检索行里只有"论文保密"文本，无 `paper_link.asp` |
| C7 | 站点慢且状态化 | 阅读器是 JSP 会话；不宜高并发 |
| C8 | 论文受版权保护 | 仅个人学习研究使用，不传播，不公开分享 |

### 已验证的协议路径

```
登录   GET http://thesis.lib.sjtu.edu.cn/  →302→ JAccount 扫码 →302→ index.asp?jatkt=… → index.asp
检索   GET sub.asp?content=&choose_key=&xuewei=&px=&page=     (20 条/页，9 列 table)
详情   GET sub2.asp?paperid=                                    (题名/英文题名/摘要/关键词/作者/院系/专业/导师/学位/年度)
正文   GET paper_link.asp?paperid=&link_type= →302 onlinePDF →302 pdfjavaServlet →302 pdfindex.jsp?fid=
阅读器 GET pdfindex.jsp?fid=  → 隐藏域 sm_img_url(前缀) / endpage(总页数) / pagewidth,pageheight
图片   GET :8443/read/store/{前缀}/P01_{n:05d}.jpg   (JPEG, 1000×1414)
```

## 4. 方案取舍

* **A. requests 为主，浏览器只做登录（选中）**：登录用 Playwright 无头取二维码 → 用户手机扫码 → 落盘 `storage_state`；其余全部 requests + lxml。快、可单测（HTML/JPEG 存 fixture 离线跑）、按篇并行。风险是站点若改成纯 JS 渲染需补浏览器兜底。
* **B. 全 Playwright**：抗前端改版，但慢一个数量级、内存高、几乎无法单测；2026 版已验证其在翻页与日志抓取上脆弱。
* **C. 混合自动降级**：最鲁棒，但双代码路径、测试面翻倍，v1 性价比低。

选 A。浏览器保留为窄接口（`auth` 模块），只出现在登录/刷新路径。

## 5. 架构

### 5.1 包结构

```
sjtu_thesis/
  cli/
    app.py            # typer 入口，注册子命令
    login.py  search.py  info.py  download.py  batch.py  lib.py  doctor.py
  auth.py             # 扫码登录、会话落盘/加载、过期探测
  client.py           # requests.Session 封装：代理、重试、限速、错误分类
  models.py           # pydantic: ThesisRecord / ReadSession / DownloadState
  search.py           # 查询构造、分页、结果表解析
  detail.py           # sub2.asp 元数据 + 摘要解析
  reader.py           # fid 解析、隐藏域提取、图片 URL 构造
  images.py           # 图片就绪轮询、下载、校验、断点
  assemble.py         # 图片 → PDF（PyMuPDF），嵌入元数据，原子写入
  store.py            # SQLite：theses / downloads / FTS5
  paths.py            # XDG 路径：配置、缓存、输出目录
  errors.py           # 异常层次
  progress.py         # rich 进度条与日志
tests/
  fixtures/           # search.html, sub2.html, pdfindex.html, P01_*.jpg ×3
  unit/  live/
```

### 5.2 数据流（单篇）

```
paperid ──reader.resolve──> fid ──reader.open──> {store_prefix, endpage, page_size}
   │                                              │
   │                                              ▼
   │                                   images.ensure_all(poll until ready)
   │                                              │
   ▼                                              ▼
store.upsert(downloads) ◄──status── images.verify ──> assemble.build_pdf → 原子改名 → store 记录 sha256
```

### 5.3 会话与认证（`auth.py`）

* 存储位置：`~/.config/sjtu-thesis/session.json`，权限 `0600`；含 cookies（domain `.sjtu.edu.cn`，同时覆盖 `:8443`）+ `saved_at` + `source`（qr / imported）。
* 登录流程：
  1. Playwright headless 打开首页，跟随 302 落到 JAccount。
  2. 每秒检查：宿主是 `jaccount.sjtu.edu.cn` 且 `#qr-img` 可见 → 截图 → 解码 QR 文本 → 用 `segno` 按整数倍重绘 → 半块字符（`▀▄█`）打印到终端；`qr_img.src` 变化（URL 里 `ts` 变）时重绘。同时在临时文件保存 PNG 作为兜底，并打印路径。
  3. 宿主回到 `thesis.lib.sjtu.edu.cn` 即成功；超时 300s 报 `AuthTimeout`。
  4. 导出 `storage_state` → 转 cookie jar → 立即做一次"检索页含 table"的验证，成功才落盘。
* 依赖：`playwright`（浏览器复用系统已有 Chromium，`--no-sandbox`）、`zxing-cpp`（解码 QR）、`segno`（重绘）。若解码失败，退化为"给出 PNG 路径让用户自己打开"，不阻塞。
* **过期判定**（三者都查，缺一不可）：
  1. 请求用 `allow_redirects=False`，或检查 `r.history` 里是否出现 `jaccount.sjtu.edu.cn`；
  2. 响应 200 但页内无数据表时，再看是否含 `共 0 条记录`（实测真正的空结果是 200 + 无 table + 有该文案）；
  3. 两者都不满足 ⇒ 视为会话可疑，进入刷新流程。

  仅凭"没有表格"不能判过期，会把"零结果"误报成掉线。
* **刷新策略（响应式，仅一次）**：判定为 `AuthRequired` 时，`auth.refresh()` 用已存 `storage_state` 启动一次无头浏览器，访问检索 URL；若落回 `thesis.lib.sjtu.edu.cn` 且页面有数据表，则重存会话、**重试原请求一次**；仍失败才向用户抛 `AuthRequired` 并提示 `sjtu-thesis login`。
  实测：只保留 JAccount SSO cookie 的纯 requests 无法恢复（302 回来但查询参数被剥离）；无头浏览器导航可以静默恢复。因此刷新必须借浏览器，且只能这样恢复。
* 不做定时主动刷新（无可靠的 `expires_hint`）：`saved_at` 只写入文件用于诊断，不参与决策。

### 5.4 HTTP 客户端（`client.py`）

* 单一 `requests.Session`，`trust_env=True`（**必须尊重代理**，见 C2）。
* 默认 UA 固定为桌面 Chrome；`Referer` 在取图时设为阅读器 URL。
* 限速：全局令牌桶，页图请求最小间隔 0.12s + 抖动；同域 429/5xx 指数退避（0.5→1→2→4s，最多 4 次），尊重 `Retry-After`。
* 编码：`resp.content` 交给 `lxml.etree.HTMLParser(encoding="utf-8")`，不用 `resp.text`（见 C4）。
* 响应分类（`errors.py`）：
  | 现象 | 异常 | 处置 |
  |---|---|---|
  | 302 到 jaccount | `AuthRequired` | 先静默刷新一次并重试；仍失败才提示 `login` |
  | 200 且 body 含 `不能打开`（≈82B） | `CampusNetworkRequired` | 提示检查 VPN/代理，建议跑 `doctor` |
  | 302 链无 `fid` | `ResolveError` | 记录，跳过该篇 |
  | 图片 404 | `ImageNotReady` | 进入就绪轮询 |
  | 图片 200 但非 JPEG | `IntegrityError` | 重试，仍失败则记缺页 |
  | 429/5xx | `TransientError` | 退避重试 |

### 5.5 检索与详情（`search.py` / `detail.py`）

* 查询参数映射（CLI 名 → 站点 token）：主题 `topic`、题名 `title`、关键词 `keyword`、作者 `author`、院系 `department`、专业 `subject`、导师 **`teacher`**（注意：`mentor` 返回零行）、年份 `year`。学位 `0=硕博,1=博士,2=硕士`；排序 `1=题名,2=年度`。
* 解析：定位含 9 列表头的 `<table>`，逐行取 9 个 `<td>`；`操作` 列里 `paper_link.asp?paperid=` 存在即可下载，否则标 `embargoed`。
* 分页：从 `div.pagination` 的链接里取最大页码；也支持 `--max-pages` 与 `--all`。
* 详情：`sub2.asp?paperid=` 解析"标签：值"对（中文题名/英文题名/摘要/关键词/作者/院系/专业/导师姓名/授予学位/授予年度）。
  * **摘要的单元格在 `摘要：` 标签行之前**（紧随英文题名行），标签行后面跟一个空行——按"标签后取值"会取到空。
  * 详情页同时给出 `paper_link.asp?paperid=…&link_type=…` 的 href，所以只拿到 `paperid` 也能从这里补出 `link_type`（实测采样全部为 `yanjiu`，但不要写死）。

### 5.6 正文解析与图片（`reader.py` / `images.py`）

* `resolve(paperid, link_type)`：请求 `paper_link.asp`，手动跟随最多 8 次 302，从任一 Location 提取 `fid`。
* `open(fid)`：GET `pdfindex.jsp?fid=`，用 DOM 取隐藏域（**不要用正则**，属性顺序会变；实测出现过 `value` 在 `id` 前，正则漏读导致误判"站点受限"）。`sm_img_url` 为 `"null"` 字符串、或 `endpage` 非正整数 ⇒ `ResolveError`，并保存 HTML 供诊断。
* `ensure_all(prefix, total, workers)`：
  1. 并发（默认 2，可调）请求 `P01_{n:05d}.jpg`，通过校验即落盘 `<work>/P01_xxxxx.jpg`。
  2. 失败（404/非 JPEG/过小）进入队列，每 3s 重试一次，指数放慢到 10s，直到 `--page-timeout`（默认 120s）。
  3. 已存在且校验通过的文件直接跳过（断点续传）。
  4. 返回 `{ok: [...], missing: [...]}`。
* 校验：`len > 5000`、首两字节 `FF D8`、`PIL.Image.verify()` 通过。
* 工作目录：`{out}/.work/{paperid}/`，完成后清理；`--keep-images` 保留。

### 5.7 PDF 合成（`assemble.py`）

* PyMuPDF：按 `pagewidth × pageheight`（实测 1000×1414）逐页 `insert_image`；纯 JPEG 直通，实测 47 页 6.1 MB 源图 → 6.2 MB PDF。
* 元数据：`title=中文题名`、`author=作者`、`subject="{年度} {学位} {院系}"`、`keywords=导师`。
* 缺页策略：默认**拒绝出 PDF**（抛 `IncompleteThesis`，列出缺页号）；`--allow-placeholders` 时插入带"PAGE n UNAVAILABLE"白底占位页，并在产出后于 stderr 明确列出缺页。
* 原子写入：先写 `*.pdf.tmp`，`fitz` 关闭后 `os.replace`。
* 命名：`{year}_{degree}_{author}_{title}_{paperid}.pdf`；去掉 `/ \ : * ? " < > |` 与首尾空白，标题截断至 80 字符，整体 ≤ 150 字节。

### 5.8 本地库（`store.py`）

SQLite（`~/.local/share/sjtu-thesis/library.db`）：

```sql
CREATE TABLE theses (
  paperid TEXT PRIMARY KEY, title_zh TEXT, title_en TEXT, keywords TEXT,
  author TEXT, department TEXT, major TEXT, mentor TEXT,
  degree TEXT, year TEXT, abstract TEXT,
  link_type TEXT, has_fulltext INTEGER, discovered_at TEXT, updated_at TEXT
);
CREATE TABLE downloads (
  paperid TEXT PRIMARY KEY REFERENCES theses(paperid),
  status TEXT NOT NULL,           -- pending|resolving|downloading|assembling|done|failed|embargoed
  attempts INTEGER DEFAULT 0,
  pages_total INTEGER, pages_done INTEGER,
  missing_pages TEXT,             -- JSON 数组，如 [12,13,40]；空/NULL 表示完整
  incomplete INTEGER DEFAULT 0,   -- 1 = 出过带占位页的 PDF
  fid TEXT, store_prefix TEXT,
  pdf_path TEXT, sha256 TEXT, bytes INTEGER,
  last_error TEXT, updated_at TEXT
);
CREATE VIRTUAL TABLE theses_fts USING fts5(
  title_zh, title_en, keywords, author, mentor, abstract,
  content='theses', content_rowid='rowid', tokenize='trigram'
);
```

* 以 `paperid` 为唯一键去重；重复检索只更新元数据。
* `status` 是续传的唯一真相：`batch download --status pending` 从库中取。
* **中文检索必须双通道**（实测 SQLite 3.52）：`trigram` 分词器对 ≥3 字有效（`机器学习` 命中），但 1–2 字返回 0（`量子`/`数学`/`纠缠` 全空），而中文短词极常见。故：查询 ≥3 字走 `MATCH`，≤2 字走 `LIKE '%q%'`（限定题名/英文题名/关键词/作者/导师列）。2 万行实测：trigram 0.9ms，LIKE 4.7ms。不引入 jieba 等外部分词器。
* `lib verify`：重算 `sha256`；`pages_total` 与实际页数比对；`incomplete=1` 或 `missing_pages` 非空时**报失败**，避免"带占位页的 PDF"被当成完整件。

### 5.9 CLI 面（typer）

```
sjtu-thesis login [--force] [--timeout 300]
sjtu-thesis search "机器学习" [--by topic|title|keyword|author|department|subject|mentor|year]
                              [--degree master|phd|both] [--sort year|title]
                              [--page N] [--max-pages N] [--save] [--json|--csv]
sjtu-thesis info <paperid> [--json]
sjtu-thesis download <paperid>... [--title TEXT] [--out DIR] [--jobs 2] [--page-workers 2]
                                    [--page-timeout 120] [--force] [--keep-images]
                                    [--allow-placeholders]
sjtu-thesis batch download [--query TEXT] [--by ...] [--max-pages N | --all]
                           [--ids-file FILE] [--status pending] [--jobs 2] [--dry-run]
sjtu-thesis batch retry [--status failed]   # failed → pending，供重跑
sjtu-thesis lib search "关键词" [--limit 20] [--json]
sjtu-thesis lib list [--status done|failed|pending] [--limit 50]
sjtu-thesis lib stats
sjtu-thesis lib verify [--fix]
sjtu-thesis lib export [--format csv|json|bibtex] [--out FILE]
sjtu-thesis doctor
```

全局：`--verbose / -q`、`--config PATH`、`--no-color`。
`doctor` 检查：代理环境变量 → 主站可达性 → 会话有效性 → `:8443` 图片可达（用一篇已知论文探一页）→ 输出结论与修复建议。

**按标题下载的解析规则**（v1 支持，因为这是用户最自然的输入方式）：
1. 规范化（全角→半角、去首尾空白、折叠内部空白、去标点差异）后**精确匹配** `title_zh`；
2. 唯一命中 → 直接用该 `paperid`；
3. 多条命中 → **列出候选（标题/作者/年份/paperid）并退出码 2**，要求改用 `--paperid`，绝不自动挑第一条；
4. 零命中 → 先用该词跑一次 `search --by title` 提示近似结果，再退出。

**批量选择的默认值**：`batch download --query` 省略 `--max-pages` 时**只取第 1 页**（20 条）；全量必须显式 `--all`。避免对慢而状态化的站点误触发大规模抓取。`--dry-run` 只打印将入队的内容与条数。

### 5.10 并发模型

* 篇级并发（`--jobs`，默认 2）：`ThreadPoolExecutor`，每篇独立 `Session` 视图，共享 cookie。
* 页级并发（`--page-workers`，默认 2）：站点慢且状态化，>3 无收益且会触发 404/封禁。
* 进度：`rich` 双层进度条（总篇数 / 当前篇页数），失败计数常驻显示。

## 6. 失败语义一览（必须满足）

| 场景 | 行为 |
|---|---|
| 会话过期 | 报 `AuthRequired`，不重试，提示 `login` |
| 无校内网络 | 首次见 `不能打开` 立即报 `CampusNetworkRequired` 并建议 `doctor`，而不是当成图片损坏重试 |
| 保密论文 | 标 `embargoed`，批量时计数但不报错 |
| 页面超时未就绪 | 保留已下页面，状态 `failed`，`last_error` 记录缺失页号；重跑自动续传 |
| 部分页永久缺失 | 默认不出 PDF；`--allow-placeholders` 才出，且 stderr 明列缺页 |
| 磁盘满/权限 | 立即失败，不留半成品（tmp 目录可重建） |

## 7. 测试策略

* 单测（离线，无需网络）：
  * fixture 来源：把 `/tmp/sjtu_spike` 下已抓到的 `search.html`、`detail_sub2.html`、`pdfindex.html`、`P01_00001..3.jpg` 复制进 `tests/fixtures/`，并**脱敏**：`fid`、`sm_img_url` 前缀、`sid`/`returl` 等会话参数统一替换为 `<FID>`/`<PREFIX>`，cookie 一律不落 fixture。另补一个"空结果页"（无 table、含 `共 0 条记录`）与一个"`sm_img_url=null`"变体。
  * 解析：保密行、`value` 在 `id` 前的隐藏域、摘要取前一行、`teacher` 参数。
  * 图片校验：正常 JPEG、82 字节 HTML 假页、截断文件。
  * 命名/消毒、SQLite 迁移、FTS 双通道（≥3 字走 MATCH，≤2 字走 LIKE）。
  * `images.ensure_all` 用假 transport 模拟"3 页就绪→再 5 页→全齐"的时序。
  * `auth` 的过期判定：构造"无 table + 无 共0条记录"与"无 table + 有 共0条记录"两种响应。
* 集成（`-m live`，需会话 + 校内网络）：由环境变量 `SJTU_LIVE=1` 开启，未设置时整套跳过（CI 默认不跑）。单篇端到端断言 `page_count == endpage`、首页非空白。
* 回归基线：用一篇固定 `paperid` 作为 smoke；`doctor` 在 CI 里只跑"无网络时的错误信息"分支。

## 8. 里程碑

| 阶段 | 交付 | 验收 |
|---|---|---|
| M0 | 包骨架、`errors`/`client`/`auth`、fixtures 采集 | `login` 能出二维码、落盘会话；`doctor` 通过 |
| M1 | `search` / `info` | 检索结果与网页一致；CSV/JSON 可导出 |
| M2 | `download` 单篇 | 端到端出 PDF，页数 == `endpage`；断点续传（杀进程后重跑） |
| M3 | `batch`（元数据入库 + 批量下载） | 50 篇批量：逐篇状态可查，失败可重跑 |
| M4 | `lib`（检索/列表/统计/校验/导出） | 全库检索 < 100ms；verify 能发现被截断的 PDF |
| M5 | 打包（`pyproject.toml`，console script `sjtu-thesis`）、README、`doctor` 完善 | `pipx install .` 后直接可用 |

## 9. 依赖

运行时：`typer`、`rich`、`requests`、`lxml`、`PyMuPDF`、`playwright`、`segno`、`zxing-cpp`、`pillow`、`platformdirs`。
开发：`pytest`、`pytest-cov`、`ruff`、`mypy`。

浏览器复用 Playwright 自带 Chromium（`playwright install chromium`），不依赖系统 Chrome。

## 10. 留给实现者的判断

* QR 是否用 `zxing-cpp` 解码后 `segno` 重绘，还是直接用终端半块渲染原图——取决于解码失败率；两者都保留，失败回落到"打印 PNG 路径"。
* `images` 的轮询节奏（3s→10s）与并发数需在真实网络下再标定一次；若 404 比例很高，改为"先顺序取前 3 页触发生成，再并发"。
* `lib export --format bibtex` 是否值得做，看是否需要与文献管理工具联动。
* 是否把 `abstract` 全文入库（v1 建议入，便于 `lib search` 命中正文主题）。

## 11. 后续（不在本次范围）

* v2：PDF → Markdown。因 C5（无文字层），需 OCR 方案选型（PaddleOCR / tesseract / docling），并保留版面（标题层级、图注、公式）。
* v3：局域网 Web 阅读器 / OPDS，解决手机平板访问；或直接输出适配 iPad 的目录结构。
* 可选：按院系/年份自动归档目录树；与 Zotero 联动。
