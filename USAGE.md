# sjtu-thesis 命令手册

安装后命令名为 `sjtu-thesis`。所有子命令都支持 `--help`，本文件是它的完整展开版。

## 通用约定

| 事项 | 说明 |
|---|---|
| 会话 | `~/.config/sjtu-thesis/session.json`，权限 0600，只存 cookie |
| 本地库 | `~/.local/share/sjtu-thesis/library.db`（SQLite） |
| 输出 | 默认彩色表格；`--json` / `--csv` 给脚本用 |
| 正文图片 | 只对校内网络出口提供，需校园 VPN/代理 |

退出码：`0` 成功 · `1` 一般失败 · `2` 题名歧义 · `3` 需要登录 · `4` 需要校内网络

---

## login

登录一次可长期复用；二维码每分钟刷新，终端显示不清时也可打开提示里的 PNG。

| 参数 | 默认 | 说明 |
|---|---|---|
| `--force` | 关 | 忽略已存会话，强制重新扫码 |
| `--timeout` | `300.0` | 等待扫码的秒数 |

```bash
sjtu-thesis login                    # 首次登录；已有会话时直接返回
sjtu-thesis login --force            # 换账号，或会话彻底失效
sjtu-thesis login --timeout 600      # 手机不在手边，多等一会儿
```

---

## doctor

自检四项：代理环境变量、主站可达、会话有效、正文图片可达。

| 参数 | 默认 | 说明 |
|---|---|---|
| `--probe` | `160315` | 用哪篇论文探测图片通道 |

```bash
sjtu-thesis doctor
sjtu-thesis doctor --probe 167090    # 换一篇探测（某篇下架时用）
```

任何一项失败都会给出对应修复建议；退出码 3 表示要重新登录，4 表示缺校内网络。

---

## search

检索不写库，只显示；加 `--save` 才入库。

| 参数 | 默认 | 说明 |
|---|---|---|
| `QUERY` | 必填 | 检索词 |
| `--by` | `topic` | `topic` 主题 / `title` 题名 / `keyword` 关键词 / `author` 作者 / `department` 院系 / `subject` 专业 / `mentor` 导师 / `year` 年份 |
| `--degree` | `both` | `both` / `phd` 博士 / `master` 硕士 |
| `--sort` | `year` | `year` 按年度倒序 / `title` 按题名字顺 |
| `--page` | `1` | 起始页，每页 20 条 |
| `--max-pages` | `1` | 从起始页连续抓几页 |
| `--save` | 关 | 结果写入本地库（可下载的进 `pending` 队列，保密标记 `embargoed`） |
| `--json` / `--csv` | 关 | 机器可读输出，两者互斥 |
| `--wide` | 关 | 表格额外显示序号、院系、专业（建议终端 ≥120 列，太窄会提示；完整字段用 `--json`） |

```bash
sjtu-thesis search "机器学习"                          # 主题检索，第 1 页 20 条
sjtu-thesis search "陆心怡" --by author                # 按作者
sjtu-thesis search "张小群" --by mentor --degree phd   # 某导师的博士论文
sjtu-thesis search "计算机" --by department --max-pages 3
sjtu-thesis search "量子纠缠" --by title --wide        # 宽表：带院系与专业
sjtu-thesis search "联邦学习" --save --json > fl.json  # 入库同时导出 JSON
```

> 站点一次只支持**一个**检索键（网页下拉是单选），所以"导师 + 年份"要分两步：先抓下来入库，再用 `lib search` 组合查询。

---

## info

查看单篇元数据与摘要；本地库没有时会现场抓详情页并入库。

| 参数 | 默认 | 说明 |
|---|---|---|
| `PAPERID` | 必填 | 论文编号，如 `160315` |
| `--json` | 关 | 输出完整 JSON（含摘要、关键词） |

```bash
sjtu-thesis info 160315
sjtu-thesis info 160315 --json | jq -r .abstract
```

---

## download

按 `paperid` 或精确题名下载，产出 `{年份}_{学位}_{作者}_{题名}_{paperid}.pdf`。

| 参数 | 默认 | 说明 |
|---|---|---|
| `PAPERID...` | — | 一个或多个论文编号 |
| `--title` | — | 按题名下载，可重复；**规范化后精确匹配**，多命中时列候选并退出（码 2） |
| `--out` | `theses` | PDF 输出目录 |
| `--jobs` | `2` | 同时下载的论文数 |
| `--page-workers` | `2` | 单篇内部的并发页数 |
| `--page-timeout` | `120.0` | 等待服务端生成页面图的墙钟上限（秒） |
| `--force` | 关 | 忽略已完成记录重新下载 |
| `--keep-images` | 关 | 保留逐页 JPEG（默认删掉临时目录） |
| `--allow-placeholders` | 关 | 缺页时仍出 PDF，缺页插入 `PAGE n UNAVAILABLE` 占位页 |
| `--dry-run` | 关 | 只显示计划，不下载 |

```bash
sjtu-thesis download 160315
sjtu-thesis download 160315 167090 --jobs 2 --out ~/theses
sjtu-thesis download --title "基于异常检测算法的量子纠缠态检测"
sjtu-thesis download 160315 --allow-placeholders   # 缺页也要一份
sjtu-thesis download 160315 --dry-run
```

- 缺页时**默认不出 PDF**（码 1 并列出缺页号），先 `batch retry` 或稍后重跑通常能补齐。
- 中断后重跑同一条命令即可续传，已校验通过的页面不会重复请求。

---

## batch harvest

只采元数据（含摘要），不下载正文。

| 参数 | 默认 | 说明 |
|---|---|---|
| `QUERY` | 必填 | 检索词 |
| `--by` / `--degree` / `--sort` | `topic` / `both` / `year` | 同 `search` |
| `--max-pages` | `1` | 抓几页；全量必须显式 `--all` |
| `--all` | 关 | 抓到最后一页（有 500 页安全上限，触顶会警告） |
| `--no-detail` | 关 | 不进详情页，更快但没有摘要 |
| `--dry-run` | 关 | 只统计条数，不写库 |

```bash
sjtu-thesis batch harvest "机器学习" --max-pages 5
sjtu-thesis batch harvest "机器学习" --all --dry-run   # 先看规模
sjtu-thesis batch harvest "量子" --by title --no-detail
```

---

## batch download

按队列批量下载。队列来源优先级：`--ids-file` > `--query` > `--status`。

| 参数 | 默认 | 说明 |
|---|---|---|
| `--query` | — | 先按该词采集元数据，再下载 |
| `--ids-file` | — | 文本文件，每行一个 paperid |
| `--status` | `pending` | 按库中状态取队列 |
| `--max-pages` / `--all` | `1` / 关 | 配合 `--query` 的采集范围 |
| `--out` | `theses` | 输出目录 |
| `--jobs` / `--page-workers` / `--page-timeout` | `2` / `2` / `120.0` | 同 `download` |
| `--allow-placeholders` | 关 | 缺页时仍出 PDF |
| `--dry-run` | 关 | 只显示队列条数 |

```bash
sjtu-thesis batch download --dry-run                   # 先看队列有多少篇
sjtu-thesis batch download --status pending --jobs 2
sjtu-thesis batch download --ids-file ids.txt
sjtu-thesis batch download --query "机器学习" --max-pages 2
```

---

## batch retry

把失败的条目重新放回 `pending`，下次 `batch download` 会再试。

| 参数 | 默认 | 说明 |
|---|---|---|
| `--status` | `failed` | 把哪个状态重置为 `pending` |

```bash
sjtu-thesis batch retry
```

---

## lib search

本地库检索，不联网。≥3 字走 FTS5 trigram，1–2 字自动回退到 LIKE，所以「量子」这类短词也能命中。

| 参数 | 默认 | 说明 |
|---|---|---|
| `QUERY` | 必填 | 在题名、英文题名、关键词、作者、导师、摘要中匹配 |
| `--limit` | `20` | 返回条数 |
| `--json` | 关 | 输出 JSON |

```bash
sjtu-thesis lib search "量子"
sjtu-thesis lib search "张小群" --limit 50
```

---

## lib list

| 参数 | 默认 | 说明 |
|---|---|---|
| `--status` | 全部 | `done` / `failed` / `pending` / `embargoed` |
| `--limit` | `50` | 返回条数 |

```bash
sjtu-thesis lib list --status failed
```

---

## lib stats

无需参数，打印记录总数、各状态计数、已下载总大小。

```bash
sjtu-thesis lib stats
```

---

## lib verify

逐篇校验：文件存在、`sha256` 匹配、页数等于记录、无缺页标记。

| 参数 | 默认 | 说明 |
|---|---|---|
| `--fix` | 关 | 把有问题的记录重置为 `pending`，方便重新下载 |

```bash
sjtu-thesis lib verify
sjtu-thesis lib verify --fix
```

---

## lib export

| 参数 | 默认 | 说明 |
|---|---|---|
| `--format` | `csv` | `csv` / `json` / `bibtex` |
| `--out` | 标准输出 | 写入文件；CSV 用 `utf-8-sig`，Excel 直接可读 |
| `--status` | 全部 | 只导出某状态 |

```bash
sjtu-thesis lib export --format bibtex --out refs.bib
sjtu-thesis lib export --format csv --status done --out done.csv
```

---

## 典型工作流

**① 找一篇并下载**

```bash
sjtu-thesis search "量子纠缠" --by title
sjtu-thesis download 160315
```

**② 按导师批量收集**

```bash
sjtu-thesis batch harvest "张小群" --by mentor --all
sjtu-thesis batch download --status pending --jobs 2
sjtu-thesis lib verify
```

**③ 采集后组合检索（导师 + 年份 + 学位）**

```bash
sjtu-thesis batch harvest "机器学习" --max-pages 10
sjtu-thesis lib search "张小群"
sjtu-thesis lib export --format csv --out ml.csv
```

**④ 失败重试**

```bash
sjtu-thesis lib list --status failed     # 看缺什么
sjtu-thesis batch retry
sjtu-thesis batch download --jobs 2
```
