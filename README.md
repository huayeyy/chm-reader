# CHM Modern Web Reader (`chm-reader`)

把传统 `.chm` 跑团规则书打包成**双协议纯静态现代网页阅读器**（一书一包、零后端依赖）：
- **PC 本地即开**：群友解压后直接双击 `index.html` 或 `打开阅读器.bat`（`file://` 协议全功能可用，无跨域限制）。
- **手机与离线**：同一份产物部署到任意静态托管（Cloudflare Pages / EdgeOne Pages / GitHub Pages）即可手机浏览器秒开，支持 PWA 整书离线缓存。

## 目录结构

```text
chm-reader/
├─ build.py          # 构建入口 CLI（支持 .chm 或已解包目录）
├─ builder/          # 解包 / HHC+HHK解析 / 优先级分级 / HTML清洗 / 64分片索引 / 打包
├─ presets/          # 来源优先级预设（如 dnd5e.json）
├─ reader/           # 前端阅读器源码（原生 CSS + JS，无需 Node 构建）
└─ tests/            # 单元测试与端到端管线测试
```

## 快速构建

依赖：**Python 3.10+**（纯标准库，无需额外第三方包）+ Windows 自带 `hh.exe`（或系统 `7z`）。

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

## 索引与优先级设计

1. **词条级索引（Section-level）**：解析 HTML 时自动识别 `<h1~h6>`、Word 导出伪标题（大字号/着重色加粗标题）及内联导语标题，注入稳定锚点并拆分中英双语词条（如 `闪现术｜Blink`、`目盲Blinded`）。
2. **两级检索**：
   - **一级快查（0ms）**：常驻 `data/meta.js`，输入即匹配词条标题、中英文别名及 `.hhk` 关键词。
   - **二级全文（~15ms）**：CJK 重叠二元组 + 英文小写词元按 FNV-1a 分成 64 个分片（`data/idx/00.js ~ 63.js`），查询时仅按需加载命中的分片求交集。
3. **动态来源优先级**：
   - 构建器按 `.hhc` 顶级分支自动分级（`core > supplement > reference > setting > module > thirdparty`），支持跨卷快捷目录防抢占。
   - 阅读器内置 **优先级配置面板**，可一键切换预设方案（如 `2024 优先` / `2014 经典优先` / `仅核心与扩展`）或逐卷调节权重/屏蔽，即时重排搜索结果（偏好存于 `localStorage`）。

## 阅读器功能

- **无 `iframe` 正文渲染**：清洗 Word 冗余标签，支持 **浅色 / 暖纸 / 深色** 三主题、字号/行距/版宽调节、响应式横向滚动表格。
- **VS Code 式多标签与拖拽分屏**：
  - 单击左侧目录叶节点以斜体*预览标签*打开，**双击**叶节点固定/新建独立标签页；
  - 将目录条目、标签页或搜索结果**直接拖到编辑区右侧**即可开启双栏分屏对照（支持拖动中间分隔条调比例、同栏拖拽重排标签，关闭右栏最后一个标签自动收起分屏）。
- **顶栏直出下拉检索**：聚焦顶栏搜索框直接弹出检索面板（无全屏遮罩），支持作用域/优先级快速切换、键盘上下选择、悬停链接预览与常用规则收藏夹。
- **快捷键**：`/` 或 `Ctrl+K` 聚焦顶栏搜索，`@` 过滤目录，`Ctrl+B` 收起侧栏，`Esc` 关闭下拉面板或弹窗。

## 测试

```bat
python -m unittest discover -s tests -v
```
