# PDF 去水印 Quicker 动作 — 使用与分享指南

## 一句话

把去水印做成「选中 PDF → 右键一键处理」的桌面自动化，原文件保留，生成「原名_去水印.pdf」。

## 它能处理什么

- **分层型 PDF**（文字可选，水印是 Form XObject 覆盖物）：对象级无损删水印/推广，正文图片毫发无损
- **扫描件**（图像型）：像素法灰度遮罩去水印，连通域保护图片内容
- **内联灰字**：直接遮盖浅灰/低不透明文本水印

自动检测类型，无水印则跳过不动文件。

## 安装（2 步）

1. 安装 Python 3.8+ 并 `pip install PyMuPDF numpy scipy Pillow`
2. 把 `scripts/` 七个文件复制到你机器某目录（保持同目录），如 `D:\tools\pdfwm\`

## 接入 Quicker（推荐：导入现成动作）

1. 在该目录运行 `python gen_quicker_import.py`（自动用本目录作为 bat 路径）
2. Quicker 面板空白处**右键 →「导入动作」→ 选生成的 `PDF去水印_组合动作.json`**
3. 资源管理器选中 PDF → 面板点该动作（或绑定到右键菜单）→ 弹窗确认 → 完成

> 也可手动搭：新建动作 →「运行程序或打开文件」→ 路径 `D:\tools\pdfwm\quicker_pdf.bat`，
> 参数 `combo {选中的文件}` → 保存。任何 Quicker 版本都可用，无需专业版。

## 三种用法（Quicker）

| 想做什么 | 参数 |
|----------|------|
| 检测是否含水印（不改文件） | `detect "%选中文件%"` |
| 直接去水印 | `remove "%选中文件%"` |
| 检测→问→去（推荐） | `combo "%选中文件%"` |
| 批量静默去水印（跳过询问） | `combo "%选中文件%" --yes` |

## 脱离 Quicker 也能用

本 skill 的核心算法本来就是 Quicker 无关的。除了 Quicker，还支持三种脱离 Quicker 的形态：

- **命令行批量**：`scripts/pdf_watermark_cli.py`（目录/递归/通配符/dry-run/`--yes` 静默）
- **作为库 import**：`from pdf_watermark_cli import detect, remove, run`
- **Windows 右键「发送到」**：用 `scripts/sendto_pdf_watermark.bat` 放进 SendTo 目录

详见 `references/standalone-usage.md`。

## 常见问题

- **Q：导入 JSON 后动作找不到 python？** 确认 `where python` 能命中；否则改
  `quicker_pdf.bat` 第 30–36 行兜底路径为你机器实际路径。
- **Q：能处理整个文件夹吗？** 选中多个 PDF 一次性触发，combo 会逐个处理；或命令行
  `python quicker_pdf_combo.py *.pdf --yes`。
- **Q：原文件会被改吗？** 不会，始终生成「原名_去水印.pdf」。
- **Q：分享给别人？** 把 `scripts/` 目录 + 让对方 `pip install` 依赖即可；动作 JSON
  由对方机器 `gen_quicker_import.py` 生成（路径正确）。

## 技术说明

见 `SKILL.md` 的「关键技术坑」与 `references/quicker-json-schema.md`、`references/standalone-usage.md`。
