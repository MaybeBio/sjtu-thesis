<div align="center">

# 📚 sjtu-thesis

**上海交大学位论文 → 离线 PDF，一条命令**

扫码登录一次 · 检索 · 批量下载 · 本地建库

[![Stars](https://img.shields.io/github/stars/MaybeBio/sjtu-thesis?style=flat&color=yellow)](https://github.com/MaybeBio/sjtu-thesis)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS-lightgrey)](#)
[![Network](https://img.shields.io/badge/network-%E6%A0%A1%E5%86%85%E7%BD%91%20%7C%20VPN-orange)](#-常见问题)
[![Use](https://img.shields.io/badge/use-%E4%B8%AA%E4%BA%BA%E5%AD%A6%E4%B9%A0%E7%A0%94%E7%A9%B6-red)](#-声明)

</div>

---

## ✨ 它解决什么

| 站点的问题 | 这里的做法 |
|---|---|
| 加载慢、翻页痛苦 | 一次检索批量采元数据，一次下载整篇 PDF |
| 不能离线、手机难读 | 产出标准 PDF，任何阅读器都能看 |
| 缺页、超时、断了不知道 | 每页校验，缺页列号，可断点续传 |
| 会话过期后整批静默失败 | 自动静默刷新一次，失败给可执行提示 |

## 🚀 快速开始

**安装**（任选其一，包都一样）

```bash
pipx install sjtu-thesis          # 推荐：独立环境，命令直接可用
uv tool install sjtu-thesis       # 等价，uv 用户首选
pip install --user sjtu-thesis    # 已习惯 pip 时；系统 Python 可能被 PEP 668 拦截
```

```bash
uvx playwright install chromium   # 首次使用前跑一次（浏览器不在包里，约 130 MB）
```

```bash
sjtu-thesis login                      # ① 手机扫码（交我办 / 微信），只需一次
sjtu-thesis search "量子纠缠" --by title --save   # ② 检索并入本地库
sjtu-thesis download 160315            # ③ 下载、合成 PDF 到 ./theses
```

<details>
<summary>从源码安装（开发或需要最新代码）</summary>

```bash
git clone https://github.com/MaybeBio/sjtu-thesis && cd sjtu-thesis
uv venv .venv && uv pip install -e ".[dev]"
.venv/bin/python -m playwright install chromium
source .venv/bin/activate
```
</details>

## 🧰 命令速查

| 命令 | 用途 |
|---|---|
| `login` | 扫码登录；会话存 `~/.config/sjtu-thesis/session.json`（0600，不存密码） |
| `doctor` | 四项自检：代理 / 主站 / 会话 / 正文图片 |
| `search` | 按主题、题名、关键词、作者、院系、专业、导师、年份检索；`--json` `--csv` `--save` |
| `info` | 单篇元数据与摘要 |
| `download` | `download <paperid>` 或 `--title "完整题名"`；`--jobs` 并发，`--force` 重下 |
| `batch` | `harvest` 采元数据、`download` 按队列下载、`retry` 失败重入队 |
| `lib` | `search` / `list` / `stats` / `verify` / `export --format` csv / json / bibtex |

```bash
sjtu-thesis batch harvest "机器学习" --max-pages 5   # 默认只抓第 1 页，--all 才全量
sjtu-thesis batch download --jobs 2
sjtu-thesis lib verify                               # 校验文件、sha256、页数、缺页
```

> 题名匹配是**规范化后精确匹配**；命中多篇会列出候选并退出（码 2），绝不替你挑。缺页默认**不生成 PDF**（码 1，列出缺页号），需要带占位页的版本才加 `--allow-placeholders`。

## ❓ 常见问题

<details>
<summary><b>提示「不能打开」，或 <code>doctor</code> 的 image 项失败</b></summary>

正文图片只对校内网络出口提供。连校园 VPN/代理，并确认它对命令行生效（`echo $https_proxy`）。工具会识别这种 82 字节的假页面直接报错，不会当成图片损坏反复重试。
</details>

<details>
<summary><b>提示需要重新登录（退出码 3）</b></summary>

会话过期。先直接重跑命令——工具会用已存 cookie 静默刷新一次；仍失败再 `sjtu-thesis login`。
</details>

<details>
<summary><b>某篇论文缺页</b></summary>

页面图片由服务端异步生成，通常 20 秒内齐全。工具会自动轮询；超时后列出缺页号并记为 `failed`，稍后 `batch retry` 一般能补齐。长期缺页多半是源 PDF 本身有问题。
</details>

<details>
<summary><b>「论文保密」怎么办</b></summary>

这类论文没有正文入口。工具记为 `embargoed`，批量时计数但不算失败。
</details>

<details>
<summary><b>退出码含义</b></summary>

`0` 成功 · `1` 一般失败 · `2` 题名歧义 · `3` 需要登录 · `4` 需要校内网络
</details>

## 🛠 开发

```bash
uv venv .venv && uv pip install -e ".[dev]"
.venv/bin/pytest -q                            # 离线单测
SJTU_LIVE=1 .venv/bin/pytest -m live -v        # 需会话 + 校内网
.venv/bin/ruff check . && .venv/bin/mypy sjtu_thesis
```

## 📦 发布

```bash
uv build                                         # 构建 wheel + sdist
uvx twine check dist/*                           # 校验 README 在 PyPI 的渲染
uvx twine upload --repository testpypi dist/*    # 先演练（需 .pypirc 的 [testpypi] 段）
uvx twine upload dist/*                          # 正式发布
```

- 凭证写在 `~/.pypirc`（`username = __token__`），记得 `chmod 600`。
- 发版前改 `pyproject.toml` 的 `version`。PyPI 上的版本**不可覆盖、不可删除**，只能 yank。
- 发布后用户这样安装：

  ```bash
  pipx install sjtu-thesis          # 或：uv tool install sjtu-thesis
  uvx playwright install chromium   # 首次使用前跑一次
  ```

## 📌 后续

- **PDF → Markdown**：这些 PDF 是纯图片、没有文字层，需 OCR 与版面还原
- **局域网阅读器 / OPDS**：手机平板直接浏览本地库

## 声明

仅供个人学习研究，下载内容受版权保护，请勿传播或公开分享。保密论文不提供正文，工具如实记录并跳过。
