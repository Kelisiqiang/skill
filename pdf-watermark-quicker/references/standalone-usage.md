# 脱离 Quicker 的应用场景

本 skill 的核心去水印算法（检测 + 去除）本身就是 **Quicker 无关的**——三个脚本都支持命令行入口。
Quicker 只是其中一种「触发外壳」。当你不想依赖 Quicker 时，可用以下形态。

## 形态一：命令行批量（CLI）

入口：`scripts/pdf_watermark_cli.py`（彻底无 Quicker 依赖，不引用 `context` / `bat` / ctypes 框架）

```bash
# 单个 / 多个文件
python pdf_watermark_cli.py a.pdf b.pdf

# 目录（非递归）
python pdf_watermark_cli.py ./inbox

# 递归扫描子目录（静默批量）
python pdf_watermark_cli.py ./inbox --recursive --yes

# 通配符
python pdf_watermark_cli.py *.pdf

# 只检测不处理（dry-run）
python pdf_watermark_cli.py *.pdf --dry-run

# 指定输出目录
python pdf_watermark_cli.py ./inbox --output-dir ./clean --yes
```

参数：

| 参数 | 作用 |
|------|------|
| `--mode detect\|remove\|combo` | 仅检测 / 直接去除 / 检测后询问（默认 `combo`） |
| `--recursive` | 递归子目录 |
| `--yes` | 自动确认，批量非交互 |
| `--output-dir DIR` | 输出目录（默认原目录，生成 `原名_去水印.pdf`） |
| `--dry-run` | 只检测，不写文件 |
| `--quiet` | 减少输出 |

交互确认：可见终端用 `input()`；无控制台（如某些自动化 / 隐藏窗口）自动改用 Win32 弹窗，避免卡死。

## 形态二：作为库 import

```python
from pdf_watermark_cli import detect, remove, run

r = detect("a.pdf")          # dict: has_watermark / has_promo / confidence / doc_type / summary
print(r["confidence"], r["doc_type"])

out = remove("a.pdf")                  # 默认原目录生成 原名_去水印.pdf
out = remove("a.pdf", output_dir="clean")  # 指定输出目录
done, skip, fail = run(["a.pdf", "b.pdf"], force=True)  # 批量，返回计数
```

`detect` 返回 `detect_watermark` 的判定；`remove` 返回输出路径；`run` 批量返回 `(done, skip, fail)`。

## 形态三：Windows 右键「发送到」（替代 Quicker 的选中即处理）

1. 依赖安装：`pip install PyMuPDF numpy scipy Pillow`
2. 把 `scripts/` 整目录复制到固定位置（如 `D:\tools\pdfwm\`）
3. 把 `scripts/sendto_pdf_watermark.bat` 的**快捷方式**放进
   `%APPDATA%\Microsoft\Windows\SendTo\`（在资源管理器地址栏输入该路径回车即可打开）
4. 选中 PDF → 右键 → **发送到** → 该快捷方式 → 自动批量去水印（输出同目录 `原名_去水印.pdf`）

> 该 bat 自动定位 Python，对每个选中文件以 `--yes` 静默处理，无需弹窗；保留「选中文件即处理」体验，完全不用 Quicker。

## 与 Quicker 形态的对比

| 维度 | Quicker 形态 | 脱离 Quicker 形态 |
|------|-------------|------------------|
| 触发 | Quicker 面板/右键动作（导入 JSON 或手动搭） | CLI / 库 import / 右键「发送到」 |
| 确认交互 | ctypes 弹窗（隐藏进程下可见） | `input()`（可见终端）或 ctypes 弹窗（无控制台） |
| 最适用 | 桌面单文件一键、可分享动作 | 批量服务器任务、嵌入其他项目、无 Quicker 环境 |
| 依赖 | Python + PyMuPDF / numpy / scipy / Pillow | 完全相同 |

## 验证

`python -m py_compile scripts/pdf_watermark_cli.py` 应无错；端到端：用合成 PDF 跑
`pdf_watermark_cli.py x.pdf --yes` 后，再 `pdf_watermark_cli.py x_去水印.pdf --dry-run` 应显示无水印。
