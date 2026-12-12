# CHM Modern Web Reader (`chm-reader`)

把传统 `.chm` 跑团规则书打包成**双协议纯静态现代网页阅读器**（一书一包、零后端依赖）：
- **PC 本地即开**：群友解压后直接双击 `index.html` 或 `打开阅读器.bat`（`file://` 协议全功能可用，无跨域限制）。
- **手机与离线**：同一份产物部署到任意静态托管（Cloudflare Pages / EdgeOne Pages / GitHub Pages）即可手机浏览器秒开，支持 PWA 整书离线缓存。

## 目录结构

```text
chm-reader/
├─ CHM打包工具.bat    # 免命令行图形打包入口（双击打开，或拖入 .chm / 目录）
├─ build.py          # 构建入口 CLI / GUI（支持 .chm 或已解包目录）
├─ builder/          # 解包 / HHC+HHK解析 / 优先级分级 / HTML清洗 / 64分片索引 / 打包 / GUI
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

## 测试

```bat
python -m unittest discover -s tests -v
```
