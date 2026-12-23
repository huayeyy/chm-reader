# CHM Modern Web Reader (`chm-reader`)

把传统 `.chm` 跑团规则书打包成**双协议纯静态现代网页阅读器**（一书一包、零后端依赖），并提供 **PF 外部搜索入口（CLI + HTTP API）**：
- **PC 本地即开**：群友解压后直接双击 `index.html` 或 `打开阅读器.bat`（`file://` 协议全功能可用，无跨域限制）。
- **手机与离线**：同一份产物部署到任意静态托管（Cloudflare Pages / EdgeOne Pages / GitHub Pages）即可手机浏览器秒开，支持 PWA 整书离线缓存。
- **外部查词入口（PF）**：将 Pathfinder 规则书拆分为独立法术/物品/专长词条，通过命令行或 HTTP API 直接返回纯文本详情，方便接入骰娘、聊天机器人或脚本。

## 目录结构

```text
chm-reader/
├─ CHM打包工具.bat    # 免命令行图形打包入口（双击打开，或拖入 .chm / 目录）
├─ build.py          # 构建入口 CLI / GUI（支持 .chm 或已解包目录）
├─ search.py         # PF 外部搜索入口（构建索引 / 命令行查词 / HTTP API）
├─ builder/          # 解包 / HHC+HHK解析 / 优先级分级 / HTML清洗 / 64分片索引 / 打包 / GUI
├─ searcher/         # PF 法术/物品/专长词条提取 + SQLite FTS5 检索引擎 + HTTP 服务
├─ presets/          # 来源优先级预设（如 dnd5e.json）
├─ reader/           # 前端阅读器源码（原生 CSS + JS，无需 Node 构建）
└─ tests/            # 单元测试与端到端管线测试
```

## 快速构建

依赖：**Python 3.10+**（纯标准库，无需额外第三方包）+ Windows 自带 `hh.exe`（或系统 `7z`）。

### 方式 A：图形界面打包（免命令行）
- 双击根目录的 `CHM打包工具.bat`（或直接运行 `python build.py`）打开图形界面；
- 或直接把 `.chm` 文件 / 已解包目录拖到 `CHM打包工具.bat` 上自动开始打包。

### 方式 B：命令行构建

```bat
:: 1. 直接从 .chm 构建（自动匹配 presets/dnd5e.json，若为 5E 规则书）
python build.py "..\CHM示例\5E.2025.02.06.chm" -o out\5E_reader

:: 2. 同时生成可分发压缩包
python build.py "..\CHM示例\5E.2025.02.06.chm" -o out\5E_reader --zip

:: 3. 从已解包的网页目录构建（跳过 hh.exe 解包）
python build.py "..\归档\5E_phone\pages" --dir -o out\5E_reader

:: 4. 指定自定义优先级预设
python build.py book.chm --preset presets\dnd5e.json -o out\book_reader
```

## 阅读器功能（沉浸式现代阅读器）

- **极简毛玻璃顶栏 + 纸面正文**：无 `iframe` 正文渲染，支持 **浅色 / 暖纸 / 深色** 三主题、**无衬线 / 典籍衬线**字体、字号/行距/版宽实时预览（右上角 `Aa` 无黑遮罩浮层）以及一键 **专注模式（Zen Mode）**。
- **单一 Spotlight 检索入口（含 `@` 搜目录）**：
  - 裸输直接检索词条标题 + 全文 64 分片索引（`Ctrl+点击` / `Ctrl+Enter` 连开新标签不关闭面板）；
  - 输入 `@` 或全局按 `@` 键切换为 **`目录` 胶囊模式**，支持把目录筛选应用到左栏目录树；
  - **范围与排序分离**：范围过滤（`全部 / 仅核心 / 核心+扩展 / 仅目录`）与排序方案（`2024 优先 / 2014 经典优先 / 仅核心` + 内联分卷权重滑块实时重排）相互独立。
- **智能标签条与拖拽分屏对照**：单栏单页隐藏标签栏减少顶部堆叠，打开多标签或分屏时自动展开；支持斜体*预览标签*（双击固定）、工作区标签与分屏比例持久化、目录/标签/搜索结果直接拖到右侧分屏对比、悬停链接预览卡快捷对照与收藏。
- **移动端适配**：窄屏自动收敛为悬浮底栏 + Bottom Sheet 上拉抽屉。
- **快捷键**：`/` 或 `Ctrl+K` 打开检索，`@` 搜索目录，`Ctrl+B` 收起侧栏，`Z` 专注模式，`Esc` 关闭浮层或退出专注。

## PF 外部搜索入口（CLI + HTTP API）

基于 SQLite FTS5（CJK 双字切词 + 中英文精确/前缀索引），将 Pathfinder 规则书拆分为独立 **法术 / 物品 / 专长 / 规则页** 词条并自动跳过价格总表/列表页干扰，默认**优先返回法术与物品详情纯文本**。

### 1. 构建索引

支持直接读取已构建的 `*_reader` 目录，或直接传入原始 `.chm` / 解包目录（产物默认写入 `out/pf_search.db`）：

```bat
:: 从已构建的阅读器目录建库（推荐，约 8 秒）
python search.py index out\Pathfinder.v3.1.0.SC_reader -o out\pf_search.db

:: 或直接从 .chm 建库
python search.py index Pathfinder.v3.1.0.SC.chm -o out\pf_search.db

:: 查看索引统计
python search.py stats
```

### 2. 命令行查词

```bat
:: 简写直接查（精确/唯一命中直接展开纯文本详情；模糊多候选自动返回防刷屏列表，重名时动态补英文/书名消歧）
python search.py 挥发蒸馏丸
python search.py volatile vaporizer
python search.py 药水化为蒸汽
python search.py 火球                           # 多候选防刷屏列表

:: 常用参数
python search.py query 火球 --detail             # 强制展开排名第 1 条详情
python search.py query 火球术 --meta             # 附加来源书目
python search.py query 火球 --list -n 5          # 仅列出前 5 条候选（自动消歧）
python search.py query 猛力攻击 --type feat       # 限定词条类型（spell/item/feat/page/all）
python search.py query 挥发蒸馏丸 --json          # 输出结构化 JSON
```

返回示例（`python search.py 挥发蒸馏丸`）：

```text
挥发蒸馏丸VOLATILE VAPORIZER
灵氲：微弱变化系 施法者等级：4
价格：1环-2200gp 2环-3000gp 3环-3800gp 重量：-
配套的石灰绿药丸不能食用，不过可以将药水化为蒸汽，以供多人使用。……
制造条件：制造奇物、炼金反刍alchemical allocation（APG）
制造成本：1环-1100gp 2环-1500gp 3环-1900gp
```

### 3. HTTP API 服务

```bat
:: 默认监听 127.0.0.1:8765（需局域网或外部访问时加 --host 0.0.0.0）
python search.py serve --port 8765
```

- **搜索接口**：`GET /search?q=<关键词>`（别名 `/api/search`、`/q`），默认返回 `text/plain; charset=utf-8` 纯文本，已开启 CORS。
- **状态接口**：`GET /health`（默认 JSON，`?format=text` 返回单行纯文本）。

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `q` | 必填 | 查询词（中文名、英文名或正文片段） |
| `type` | `auto` | `auto`（优先法术/物品）\| `spell` \| `item` \| `feat` \| `page` \| `all`（支持逗号多选如 `spell,item`） |
| `limit` | `1` | 返回条数（`1..20`） |
| `mode` | `smart` | `smart`（精确/唯一展开详情，模糊多候选输出防刷屏列表，重名自动消歧）\| `detail`（强制展开）\| `list`（仅列表） |
| `format` | `text` | `text`（纯文本）\| `json`（含类型、出处、得分的结构化结果） |
| `meta` | `0` | `1` 时在正文末尾附加 `[类型 \| 来源]` |
| `candidates` | `0` | `1` 时在末尾附加其他相关候选词条 |
| `max_chars` | `0` | 单条最大字符数（`0` 不截断，适合聊天窗口限长场景） |

调用示例：

```bash
curl -G "http://127.0.0.1:8765/search" --data-urlencode "q=挥发蒸馏丸"
curl -G "http://127.0.0.1:8765/search" --data-urlencode "q=火球" -d "mode=list&limit=5"
curl "http://127.0.0.1:8765/health?format=text"
```

## 测试

```bat
python -m unittest discover -s tests -v
```
