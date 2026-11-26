# sjtu-thesis

上海交通大学学位论文（`thesis.lib.sjtu.edu.cn`）的命令行工具：一次扫码登录，之后可以检索、采集元数据、稳定下载整篇论文为 PDF，并在本地建库检索。

> 仅限个人学习研究使用。下载内容受版权保护，请勿传播或公开分享。保密论文不提供正文，工具会如实记录并跳过。

## 它解决什么

- 站点加载慢、来回翻页不便 → 一次检索批量采集元数据，一次下载整篇 PDF
- 不能离线、手机上难读 → 产出标准 PDF，任何阅读器可用
- 断网/超时/缺页无从得知 → 每页都校验，缺页明确列号，可断点续传
- 会话过期后整批静默失败 → 自动静默刷新一次，失败给出可执行提示

## 安装

需要 Python ≥ 3.11。推荐用 [uv](https://docs.astral.sh/uv/) 或 pipx：

```bash
git clone <this repo> && cd sjtu-thesis
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m playwright install chromium   # 仅登录时需要
```

或安装成全局命令：

```bash
pipx install .
```

## 快速开始

### 1. 登录（只需一次，之后可长期复用）

```bash
sjtu-thesis login
```

终端会显示二维码，用手机上的「交我办」或微信扫码并在手机上确认。会话保存在 `~/.config/sjtu-thesis/session.json`（权限 0600），**不保存账号密码**。二维码会每分钟刷新，以最新一张为准；若终端显示不清，也可以打开提示里给出的 PNG 路径扫码。

### 2. 自检

```bash
sjtu-thesis doctor
```

四项检查：代理环境变量、主站可达、会话有效、正文图片可达。

### 3. 检索

```bash
sjtu-thesis search "机器学习" --by topic --max-pages 2
sjtu-thesis search "陆心怡" --by author --json
sjtu-thesis search "量子" --by title --csv --save     # --save 同时写入本地库
```

`--by` 可选：`topic`（主题）、`title`、`keyword`、`author`、`department`、`subject`、`mentor`、`year`。
`--degree` 可选 `both`/`phd`/`master`；`--sort` 可选 `year`/`title`。

### 4. 下载

```bash
sjtu-thesis download 160315                         # 按 paperid
sjtu-thesis download --title "基于异常检测算法的量子纠缠态检测"
sjtu-thesis download 160315 160794 --jobs 2 --out ./theses
```

- 题名匹配是**规范化后精确匹配**；命中多篇时会列出候选并退出（退出码 2），必须改用 `--paperid`，不会替你猜。
- 缺页时默认**不生成 PDF**（退出码 1，并列出缺页号）；确实要一份带占位页的版本时加 `--allow-placeholders`，占位页会写明 `PAGE n UNAVAILABLE`，库里也会标记 `incomplete`。
- 中断后重跑同一条命令即可续传：已下载且校验通过的页面不会重复请求。

### 5. 批量

```bash
sjtu-thesis batch harvest "机器学习" --max-pages 5      # 只采元数据（含摘要）
sjtu-thesis batch harvest "机器学习" --all --dry-run    # 先看规模，不写入
sjtu-thesis batch download --ids-file ids.txt          # 每行一个 paperid
sjtu-thesis batch download --query "机器学习" --jobs 2
sjtu-thesis batch retry                                # 把 failed 重新入队
```

批量默认只取检索结果的第 1 页（20 条）；要全量必须显式 `--all`。

### 6. 本地库

```bash
sjtu-thesis lib search "量子"        # 题名/作者/导师/关键词/摘要，中文短词也能命中
sjtu-thesis lib list --status failed
sjtu-thesis lib stats
sjtu-thesis lib verify [--fix]      # 校验文件存在、sha256、页数、是否缺页
sjtu-thesis lib export --format bibtex --out refs.bib
```

## 常见问题

**正文图片下载失败，提示「不能打开」或 doctor 的 image 项失败**
正文图片只对校内网络出口提供。请连接校园 VPN/代理，并确认 `HTTP_PROXY`/`HTTPS_PROXY` 对命令行生效（`echo $https_proxy`）。工具识别这种 82 字节的假页面并直接报错，不会当成图片损坏反复重试。

**提示需要重新登录 / 退出码 3**
会话过期。先尝试直接重跑命令：工具会用已存 cookie 静默刷新一次；仍失败再 `sjtu-thesis login`。

**某篇论文缺页**
服务端页面图片是异步生成的，通常 20 秒内齐全。工具会自动轮询；超时后会明确列出缺页号并保持 `failed` 状态，稍后 `batch retry` 重跑通常即可补齐。若长期缺页，可能是该 PDF 源文件本身有问题。

**「论文保密」**
检索结果里这类论文没有正文入口。工具将其记为 `embargoed`，批量时计数但不算失败。

**退出码**
`0` 成功；`1` 一般失败；`2` 题名歧义；`3` 需要登录；`4` 需要校内网络。

## 开发

```bash
.venv/bin/pytest -q                 # 离线单测
SJTU_LIVE=1 .venv/bin/pytest -m live -v   # 需要会话 + 校内网络的集成测试
.venv/bin/ruff check . && .venv/bin/mypy sjtu_thesis
```

设计文档：`docs/superpowers/specs/2026-11-26-sjtu-thesis-cli-design.md`
实现计划：`docs/superpowers/plans/2026-11-26-sjtu-thesis-cli.md`

## 后续

- PDF → Markdown：这些 PDF 是纯图片、没有文字层，需要 OCR 与版面还原，单独设计。
- 局域网 Web 阅读器 / OPDS，方便手机平板直接浏览本地库。
