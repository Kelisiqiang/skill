#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
quicker_pdf_combo.py — Quicker「PDF 去水印（检测→询问→去除）」组合动作
========================================================================
一个动作完成三件事：
  1. 检测选中 PDF 是否含水印/推广覆盖物（复用 quicker_pdf_detect.py）
  2. 弹窗询问是否去除（Quicker 内用 context.ShowConfirm；命令行用 y/N）
  3. 确认后去除，在原目录生成「原名_去水印.pdf」（复用 quicker_pdf_remove.py）

自包含说明：
  · 本脚本与 quicker_pdf_detect.py、quicker_pdf_remove.py 放在同一目录，
    运行时会自动 import 这两个兄弟脚本中的 detect_watermark / process_file。
  · 依赖：系统 Python 3.8+ + pip install PyMuPDF numpy scipy Pillow

用法：
  · Quicker：选中 PDF → 运行程序 → python quicker_pdf_combo.py "%选中文件%"
  · 命令行：python quicker_pdf_combo.py a.pdf b.pdf            （逐个询问）
           python quicker_pdf_combo.py a.pdf --yes             （自动确认，批量用）
"""
import os
import sys
import argparse
from pathlib import Path

# 把本脚本所在目录加入搜索路径，便于 import 两个兄弟脚本
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    from quicker_pdf_detect import detect_watermark
    from quicker_pdf_remove import process_file
except Exception as _imp_err:  # 兄弟脚本缺失或依赖未装
    print("导入失败：%s" % _imp_err)
    print("请确保 quicker_pdf_detect.py / quicker_pdf_remove.py 与本文件同目录，"
          "且已 pip install PyMuPDF numpy scipy Pillow")
    sys.exit(1)


# ====================== Quicker / CLI 交互 ======================
def _get_files():
    try:
        fs = context.GetFiles()
        if fs:
            return [str(x) for x in fs]
    except Exception:
        pass
    return sys.argv[1:]


def _toast(msg, kind="success"):
    try:
        context.ShowToast(msg, kind)
    except Exception:
        pass


def _confirm_gui(title, content):
    """脱离 Quicker 时（如被 Quicker 的隐藏 CMD 进程调用），用 Win32 弹窗确认。"""
    try:
        import ctypes
        MB_YESNO = 0x4
        MB_ICONQUESTION = 0x20
        MB_SYSTEMMODAL = 0x1000  # 强制置顶 + 模态，确保隐藏窗口下也能看到
        res = ctypes.windll.user32.MessageBoxW(
            0, content, title, MB_YESNO | MB_ICONQUESTION | MB_SYSTEMMODAL)
        return res == 6  # IDYES = 6
    except Exception:
        return None


def _confirm(title, content):
    """优先级：Quicker 内确认框 → --yes 自动确认 → 原生 Win32 弹窗 → 命令行 y/N（仅非 Windows 退化）。"""
    try:
        return bool(context.ShowConfirm(title, content))
    except Exception:
        pass
    if "--yes" in sys.argv:
        return True
    ans = _confirm_gui(title, content)
    if ans is not None:
        return ans
    try:
        a = input("%s\n%s\n[y/N]: " % (title, content)).strip().lower()
        return a in ("y", "yes", "是")
    except Exception:
        return False


def _describe_short(r):
    label = "推广覆盖物" if (r["has_promo"] and not r["has_watermark"]) else "水印"
    return label


def run_quicker():
    files = _get_files()
    pdfs = [f for f in files if f.lower().endswith(".pdf")]
    if not pdfs:
        _toast("未获取到 PDF（请在资源管理器选中 PDF 后触发动作）", "error")
        return

    done = skip = fail = 0
    for p in pdfs:
        try:
            r = detect_watermark(p)
        except Exception as e:
            _toast("检测失败：%s" % os.path.basename(p), "error")
            print("❌ 检测失败 %s: %s" % (p, e))
            fail += 1
            continue

        if not (r["has_watermark"] or r["has_promo"]):
            _toast("无水印，无需处理：%s" % os.path.basename(p), "success")
            skip += 1
            continue

        label = _describe_short(r)
        content = ("检测到%s（类型：%s，置信度 %.2f）。\n"
                   "是否去除并生成「%s_去水印.pdf」？\n\n%s"
                   % (label, r["doc_type"], r["confidence"],
                      Path(p).stem, r["summary"]))
        if not _confirm("PDF 去水印", content):
            _toast("已取消：%s" % os.path.basename(p), "success")
            skip += 1
            continue

        try:
            out = process_file(p)
            _toast("已去水印：%s" % os.path.basename(out), "success")
            done += 1
            print("✔ %s → %s" % (p, out))
        except Exception as e:
            _toast("去除失败：%s" % os.path.basename(p), "error")
            print("❌ 去除失败 %s: %s" % (p, e))
            fail += 1

    _toast("完成：去除 %d / 跳过 %d / 失败 %d" % (done, skip, fail),
           "success" if fail == 0 else "error")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="PDF 去水印（检测→询问→去除 组合动作）")
    ap.add_argument("inputs", nargs="*", help="PDF 文件路径或目录")
    ap.add_argument("--yes", action="store_true", help="自动确认（批量/非交互用）")
    args = ap.parse_args()

    files = []
    for s in (args.inputs or _get_files()):
        pp = Path(s)
        if pp.is_dir():
            files += [str(x) for x in sorted(pp.glob("*.pdf")) if "_去水印" not in x.name]
        elif s.lower().endswith(".pdf"):
            files.append(s)

    if not files:
        print("未找到待处理 PDF。")
    else:
        print("待处理: %d 个\n%s" % (len(files), "=" * 50))
        run_quicker()
        print("完成!")
