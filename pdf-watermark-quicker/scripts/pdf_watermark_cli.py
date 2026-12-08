#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pdf_watermark_cli.py — 脱离 Quicker 的 PDF 去水印命令行 / 库入口
==================================================================
把 pdf-watermark-quicker 的去水印能力做成「不需要 Quicker」的形态：

  · 命令行批量：
      python pdf_watermark_cli.py a.pdf b.pdf
      python pdf_watermark_cli.py ./inbox --recursive --yes
      python pdf_watermark_cli.py *.pdf --dry-run          # 只检测不处理
  · 作为库：
      from pdf_watermark_cli import detect, remove, run

本文件不依赖 Quicker 的 context / bat / ctypes 弹窗框架，可在任意 Python 环境运行。
交互确认策略：可见终端用 input()；若以无控制台方式启动（如 Windows「发送到」且未开窗口）
则自动改用 Win32 弹窗（ctypes），避免卡死。

依赖：pip install PyMuPDF numpy scipy Pillow
"""
import os
import sys
import argparse
from pathlib import Path
from glob import glob

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from quicker_pdf_detect import detect_watermark
from quicker_pdf_remove import process_file


# ====================== 交互确认（无 Quicker 版） ======================
def _confirm(title, content, force=False):
    """优先级：--yes 自动确认 → 可见终端 input() → 无控制台 Win32 弹窗。"""
    if force:
        return True
    if sys.stdin is not None and sys.stdin.isatty():
        try:
            a = input("%s\n%s\n[y/N]: " % (title, content)).strip().lower()
            return a in ("y", "yes", "是")
        except Exception:
            pass
    try:
        import ctypes
        res = ctypes.windll.user32.MessageBoxW(
            0, content, title, 0x4 | 0x20 | 0x1000)  # YESNO | ICON? | SYSTEMMODAL
        return res == 6  # IDYES
    except Exception:
        return False


# ====================== 文件收集 ======================
def _collect(inputs, recursive):
    files = []
    for s in inputs:
        p = Path(s)
        if p.is_dir():
            pat = "**/*.pdf" if recursive else "*.pdf"
            files += [str(x) for x in sorted(p.glob(pat))
                      if "_去水印" not in x.name]
        elif p.is_file() and s.lower().endswith(".pdf"):
            files.append(s)
        else:  # 通配符未展开（cmd/某些 shell）或无后缀输入
            for h in glob(s, recursive=recursive):
                if h.lower().endswith(".pdf") and "_去水印" not in Path(h).name:
                    files.append(h)
    return files


# ====================== 库入口 ======================
def detect(path):
    """返回 detect_watermark 的判定 dict（has_watermark/has_promo/confidence/doc_type/summary）。"""
    return detect_watermark(path)


def remove(path, output_dir=None, mode="auto"):
    """去除单个 PDF 水印，返回输出文件路径。output_dir 指定则落在该目录（同名_去水印.pdf）。"""
    if output_dir:
        out = str(Path(output_dir) / (Path(path).stem + "_去水印.pdf"))
        return process_file(path, output_path=out, mode=mode)
    return process_file(path, output_path=None, mode=mode)


def run(inputs, mode="combo", recursive=False, force=False, output_dir=None,
        dry_run=False, quiet=False):
    """批量处理。返回 (done, skip, fail)。"""
    files = _collect(inputs, recursive)
    if not files:
        print("未找到待处理 PDF。")
        return 0, 0, 0
    if not quiet:
        print("待处理: %d 个%s" % (len(files), "（递归）" if recursive else ""))
    done = skip = fail = 0
    for p in files:
        try:
            r = detect_watermark(p)
        except Exception as e:
            print("❌ 检测失败 %s: %s" % (p, e))
            fail += 1
            continue
        has = r["has_watermark"] or r["has_promo"]
        if dry_run:
            print("   [%s %.2f] %s" % ("WM" if r["has_watermark"] else "PR" if r["has_promo"] else "--",
                                      r["confidence"], p))
            skip += 1
            continue
        if not has:
            if not quiet:
                print("   跳过(无水印): %s" % p)
            skip += 1
            continue
        if mode == "detect":
            print("   检测: %s -> 含水印[%.2f %s]" % (p, r["confidence"], r["doc_type"]))
            skip += 1
            continue
        label = "推广覆盖物" if (r["has_promo"] and not r["has_watermark"]) else "水印"
        if mode == "combo" and not _confirm(
                "PDF 去水印",
                "检测到%s（类型：%s，置信度 %.2f）。\n是否去除并生成「%s_去水印.pdf」？"
                % (label, r["doc_type"], r["confidence"], Path(p).stem), force):
            skip += 1
            continue
        try:
            out = remove(p, output_dir=output_dir)
            print("✔ 已去除: %s -> %s" % (p, out))
            done += 1
        except Exception as e:
            print("❌ 去除失败 %s: %s" % (p, e))
            fail += 1
    print("完成: 去除 %d / 跳过 %d / 失败 %d" % (done, skip, fail))
    return done, skip, fail


# ====================== 命令行入口 ======================
def main():
    ap = argparse.ArgumentParser(
        description="PDF 去水印（脱离 Quicker 的 CLI / 库入口）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__)
    ap.add_argument("inputs", nargs="*", help="PDF 文件 / 目录 / 通配符")
    ap.add_argument("--mode", choices=["detect", "remove", "combo"], default="combo",
                    help="detect=只检测; remove=直接去除; combo=检测后询问(默认)")
    ap.add_argument("--recursive", action="store_true", help="递归扫描子目录")
    ap.add_argument("--yes", action="store_true", help="自动确认，批量非交互")
    ap.add_argument("--output-dir", default=None, help="输出目录（默认原目录）")
    ap.add_argument("--dry-run", action="store_true", help="只检测不处理")
    ap.add_argument("--quiet", action="store_true", help="减少输出")
    args = ap.parse_args()

    if not args.inputs and not args.dry_run:
        ap.print_help()
        return
    run(args.inputs, mode=args.mode, recursive=args.recursive, force=args.yes,
        output_dir=args.output_dir, dry_run=args.dry_run, quiet=args.quiet)


if __name__ == "__main__":
    main()
