---
name: pdf-watermark-quicker
version: "1.1.1"
description: "把 PDF 去水印能力封装为 Quicker 可调用/可分享动作，并支持脱离 Quicker 的 CLI/库/右键形态：检测/去除/组合三件套 + 通用 bat 启动器 + 可导入原生 JSON 生成器 + 独立 CLI 与库入口"
author: WorkBuddy AI
trigger:
  - "pdf去水印 quicker"
  - "quicker 去水印动作"
  - "去水印 quick动作"
  - "生成去水印 quicker"
  - "pdf watermark quicker"
  - "pdf去水印 cli"
  - "去水印 脱离quicker"
---

# PDF 去水印 Quicker 动作 Skill

## 这是什么

把「PDF 去水印」能力封装成 **Quicker 可调用 / 可分享的桌面动作**。用户选中 PDF → 右键触发 →
自动检测水印/推广 → 弹窗询问 → 生成「原名_去水印.pdf」，原文件保留。

核心去水印算法（Form XObject 无损删除 / 像素法 / 自动检测）来自 `pdf-watermark-removal` skill；
本 skill 负责**上层封装与分享**，并额外提供**彻底无 Quicker 依赖**的独立 CLI/库入口，让这套能力
在任意 Python 环境（含服务器、其他项目）也能直接用。

## 文件清单

```
pdf-watermark-quicker/
├─ _meta.json
├─ SKILL.md
├─ README.md                          # 面向最终用户的部署/分享指南
├─ references/
│   ├─ quicker-json-schema.md          # Quicker 原生 JSON 格式说明
│   └─ standalone-usage.md             # 脱离 Quicker 应用场景（CLI/库/右键）详解
├─ scripts/
│   ├─ quicker_pdf_detect.py           # 动作①：仅检测
│   ├─ quicker_pdf_remove.py          # 动作②：直接去除
│   ├─ quicker_pdf_combo.py            # 动作③：检测→原生弹窗询问→去除（Quicker 用）
│   ├─ quicker_pdf.bat                 # 通用启动器：自动定位 Python + 转发文件（Quicker 用）
│   ├─ gen_quicker_import.py           # 生成可导入 Quicker 的原生动作 JSON
│   ├─ pdf_watermark_cli.py            # 【脱离 Quicker】独立 CLI + 库入口（无 context/bat 依赖）
│   └─ sendto_pdf_watermark.bat        # 【脱离 Quicker】Windows 右键「发送到」启动器
└─ assets/
    └─ PDF去水印_组合动作.json          # 已生成的原生动作（样例，路径指向 skill 自身）
```

## 何时用本 skill

- 想把去水印做成「资源管理器右键一键处理」的桌面自动化（Quicker 形态）
- 需要把去水印能力**分享给没装 WorkBuddy 的人**（对方只需 Python + PyMuPDF）
- 需要生成 Quicker「原生可导入动作 JSON」
- **脱离 Quicker**：命令行批量任务、嵌入其他 Python 项目、Windows 右键「发送到」、无 Quicker 环境

## 快速部署（3 步）

1. 依赖：在目标机器 `pip install PyMuPDF numpy scipy Pillow`
2. 把 `scripts/` 整目录复制到目标机器某处（如 `D:\tools\pdfwm\`），七个文件保持同目录
3. 二选一：
   - **A. 导入现成动作（Quicker）**：Quicker 面板右键 →「导入动作」→ 选 `assets/PDF去水印_组合动作.json`
     （若你的脚本不在 skill 目录，请先跑步骤 4 重新生成）
   - **B. 手动搭（Quicker，任意版本可用）**：新建动作 →「运行程序或打开文件」→ 路径填
     `scripts/quicker_pdf.bat`，参数填 `combo {选中的文件}` → 保存

4. （可选）重新生成指向正确路径的 JSON：
   ```
   cd D:\tools\pdfwm
   python gen_quicker_import.py            # 自动用本目录作为 bat 路径，输出同目录 JSON
   # 或自定义：python gen_quicker_import.py --script-dir D:\tools\pdfwm --out my.json
   ```

## 三个动作说明（Quicker 形态）

| 动作 | 文件 | 行为 |
|------|------|------|
| 检测 | `quicker_pdf_detect.py` | 输出是否含水印/推广、类型、置信度，不改变文件 |
| 去除 | `quicker_pdf_remove.py` | 直接生成「原名_去水印.pdf」 |
| 组合（推荐） | `quicker_pdf_combo.py` | 检测→无水印则跳过；有水印弹原生确认框→确认后去除 |

三个脚本均**双入口**：Quicker 内经 `context.GetFiles()` 取文件；命令行 `python x.py a.pdf b.pdf`
直接跑，便于批量与排查。

## 脱离 Quicker 应用场景

核心去水印算法（检测 + 去除）本就是 **Quicker 无关的**：三个脚本都有命令行入口，Quicker 只是
其中一种「触发外壳」。本 skill 额外提供**彻底无 Quicker 依赖**的独立入口，覆盖三类场景：

- **CLI 批量**：`scripts/pdf_watermark_cli.py` —— 支持目录/递归/通配符/`--dry-run`/`--yes` 静默，
  详见 `references/standalone-usage.md`
- **作为库 import**：`from pdf_watermark_cli import detect, remove, run`，嵌入其他项目
- **Windows 右键「发送到」**：`scripts/sendto_pdf_watermark.bat` 放进 SendTo 目录，选中 PDF 右键即处理

无论哪种形态，依赖都只有 `pip install PyMuPDF numpy scipy Pillow`，且输出始终生成「原名_去水印.pdf」，原文件保留。

## 关键技术坑（必读，避免重蹈覆辙）

1. **PyMuPDF 1.28.0 的 `page.set_contents(bytes)` 抛 `ValueError: bad xref`**
   → 不能用 `set_contents` 替换整页内容流。正确做法：对 `page.get_contents()` 返回的**每个
   内容流 xref** 逐一 `doc.update_stream(xref, strip_artifact(...).encode("latin-1"))`。
   对页面直接持有的 xref 生效，共享内容流多次更新幂等无副作用。

2. **`strip_artifact` 删除水印 `Do` 块必须用栈式 `q…Q` 匹配**
   → 对 ` q /name Do Q ` 这种，若用两段独立 `depth` 循环，闭合 `Q` 会让 depth 变负、
   `Qpos` 永不赋值，整块残留并留下悬空 XObject 引用（MuPDF 报
   `cannot find XObject resource 'fzFrm0'`）。必须用 `_enclosing_q()` 求**最内层平衡**
   q…Q 对再删除。

3. **Quicker `sys:runScript` 跑的是外部隐藏进程，不注入 `context`**
   → 脚本里 `context.ShowConfirm()` 不存在；若用 `input()` 兜底，在隐藏 CMD 里会卡死。
   → 必须用 **`ctypes.windll.user32.MessageBoxW`** 弹真·置顶模态确认框（见
     `quicker_pdf_combo.py` 的 `_confirm_gui`）。脱离 Quicker 的 `pdf_watermark_cli.py`
     在无控制台时同样走这条兜底。

4. **bat 不要对 combo 强制 `--yes`**
   → combo 的「询问」靠上面第 3 点的原生弹窗；若 bat 自动追加 `--yes` 会跳过询问。
   需要批量静默时，由用户在 Quicker 参数里显式写 `combo "%选中文件%" --yes`。

5. **bat 用 `%~dp0` 相对定位脚本**，与绝对路径解耦；但兜底 Python 路径写在作者机器示例，
   部署到他人机器时若 `where python`/`py` 都找不到（极少见），需按实际路径增删
   `quicker_pdf.bat` / `sendto_pdf_watermark.bat` 的兜底列表。

6. **`classify()` 必须用「全文档」文本量判定分层/扫描，不能只看首页**（v1.1.1 修复）
   → 旧实现只取 `doc[0]` 首页文本长度 `>50` 判 `layered`，否则判 `scanned`。
   但旋转水印在 `get_text` 里会被拆成乱码点、首页正文少的真实文档（含封面/标题页/短首页）
   常被误判为 `scanned`，进而走 `process_pixel_gray` **整页栅格化、毁掉文本层**（见 memory 像素法坑）。
   → 修复：`classify` 累加**所有页**文本总长度判 `layered`；真扫描件（无 OCR 文本层）全文≈0，
   仍正确判 `scanned`。此修复同时惠及 Quicker 形态（共用 `quicker_pdf_remove.classify`）。

## 依赖

`pip install PyMuPDF numpy scipy Pillow`（Python 3.8+）

## 验证

- `python -m py_compile scripts/quicker_pdf_*.py scripts/pdf_watermark_cli.py` 应无错
- `python scripts/gen_quicker_import.py` 应生成 JSON 且自校验通过
- 用 `quicker-master/scripts/validate_action.py assets/PDF去水印_组合动作.json` 校验格式
- 脱离 Quicker 端到端：合成 PDF 跑 `python scripts/pdf_watermark_cli.py x.pdf --yes`，再
  `--dry-run` 应显示无水印
- 端到端（Quicker 形态）：合成三类（分层型/扫描件/内联灰字）含/不含水印 PDF，跑 combo 后
  detect 复测应为「无水印 置信度 1.00」，且无 MuPDF 警告、输出体积 ≤ 源文件 1.5×
