#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
quicker_pdf_remove.py — Quicker「PDF 去水印」动作（自包含）
============================================================
用法：
  · 作为 Quicker「运行Python」动作：选中 PDF → 触发 → 生成「原名_去水印.pdf」
  · 作为命令行：python quicker_pdf_remove.py a.pdf b.pdf

处理策略（自动）：
  1. LAYERED（有文本层）：
       a. 首选 Form XObject 无损删除（灰度=水印 / 黑字+页眉页脚=推广），正文图片毫发无损
       b. 兜底 inline 文本 redact（仅遮盖含推广关键词的小字 span）
  2. SCANNED（纯图/扫描件）：
       c. 像素级灰度擦除（连通域保护图片内容，JPEG 压缩）

底层规则：
  · 输出文件名 = 源文件名 + "_去水印.pdf"（原文件保留）
  · 输出体积 ≤ 源文件 1.5 倍；JPEG Q80 + garbage=4, deflate=True

依赖：PyMuPDF（必选）；numpy/Pillow/scipy（扫描件像素法用，可选）。
"""
import os
import re
import sys
import io
import argparse
from pathlib import Path

try:
    import fitz
except ImportError:
    print("错误: 请先安装 PyMuPDF  →  pip install PyMuPDF")
    sys.exit(1)


# ====================== Form XObject 无损删除法 ======================
def is_gray_form(content):
    for m in re.finditer(r'(\d*\.\d+)\s+[gG]\b', content):
        if 0.12 < float(m.group(1)) < 0.9:
            return True
    for m in re.finditer(r'(\d*\.\d+)\s+(\d*\.\d+)\s+(\d*\.\d+)\s+[rR][gG]\b', content):
        r, g, b = float(m.group(1)), float(m.group(2)), float(m.group(3))
        if abs(r - g) < 0.05 and abs(g - b) < 0.05 and 0.12 < (r + g + b) / 3 < 0.9:
            return True
    return False


def is_text_form(content):
    return 'BT' in content and 'ET' in content


def _xobj_stream_text(stream):
    """从 XObject 内容流抽取可见文字（用于推广关键词判定）。"""
    parts = re.findall(r"\((.*?)\)\s*Tj", stream)
    if not parts:
        parts = re.findall(r"\[(.*?)\]\s*TJ", stream)
    return " ".join(p for p in parts if p.strip())


def _xobj_child_map(doc, xref):
    """返回某 XObject 自身 /Resources /XObject 中的 name→xref 映射。"""
    obj = doc.xref_object(xref)
    inner = ""
    m = re.search(r'/XObject\s*<<(.*?)>>', obj, re.S)
    if m:
        inner = m.group(1)
    else:
        m2 = re.search(r'/XObject\s+(\d+)\s+0\s+R', obj)
        if m2:
            obj2 = doc.xref_object(int(m2.group(1)))
            mm = re.search(r'<<(.*?)>>', obj2, re.S)
            inner = mm.group(1) if mm else ""
    return {nm: int(xr) for nm, xr in re.findall(r'/([\w]+)\s+(\d+)\s+0\s+R', inner)}


def _xobj_bad(doc, xref, seen=None):
    """递归判断某 XObject（或其嵌套子 XObject）是否为水印/推广。"""
    if seen is None:
        seen = set()
    if xref in seen:
        return False
    seen.add(xref)
    try:
        stream = doc.xref_stream(xref).decode("latin-1", "replace")
    except Exception:
        return False
    if is_gray_form(stream):
        return True
    if is_text_form(stream):
        txt = _xobj_stream_text(stream)
        if any(kw in txt for kw in PROMO_HINTS):
            return True
    for cx in _xobj_child_map(doc, xref).values():
        if _xobj_bad(doc, cx, seen):
            return True
    return False


def _remove_xobject_names(doc, page, remove_names):
    """从页面 /Resources /XObject 中移除已删除的 XObject 名称（含间接资源，避免残留）。"""
    if not remove_names:
        return
    try:
        pd = doc.xref_object(page.xref)
    except Exception:
        return

    # 解析 /Resources（可能是间接 xref）
    m = re.search(r'/Resources\s+(\d+)\s+0\s+R', pd)
    if m:
        res_xref = int(m.group(1))
        res_obj = doc.xref_object(res_xref)
    else:
        res_xref = page.xref
        res_obj = pd

    # 解析 /XObject 字典（可能内联或间接）
    m2 = re.search(r'/XObject\s+(\d+)\s+0\s+R', res_obj)
    if m2:
        xo_xref = int(m2.group(1))
        xo_obj = doc.xref_object(xo_xref)
    else:
        m3 = re.search(r'/XObject\s*<<(.*?)>>', res_obj, re.S)
        if not m3:
            return
        xo_xref = res_xref
        xo_obj = res_obj

    try:
        if xo_xref == res_xref:
            # /XObject 内联在 /Resources（即页面）中
            new_xo = re.sub(
                r'/XObject\s*<<(.*?)>>',
                lambda mm: '/XObject <<' + ''.join(
                    re.sub(r'/' + re.escape(n) + r'\s+\d+\s+0\s+R', '', mm.group(1))
                    for n in remove_names) + '>>',
                res_obj, flags=re.S)
            doc.update_object(res_xref, new_xo)
        else:
            new_xo = re.sub(r'/' + '|'.join(re.escape(n) for n in remove_names) +
                            r'\s+\d+\s+0\s+R', '', xo_obj)
            doc.update_object(xo_xref, new_xo)
    except Exception:
        pass


def _enclosing_q(s, text):
    """Return (q_start, Q_end) of the innermost balanced q...Q pair enclosing
    position s, or None if not wrapped. Uses a real stack so nesting is handled."""
    ops = list(re.finditer(r'\b[qQ]\b', text))
    stack = []
    for i, qm in enumerate(ops):
        if qm.group() == 'q':
            stack.append(i)
        else:  # 'Q'
            if stack:
                oi = stack.pop()
                q_start = ops[oi].start()
                Q_end = qm.end()
                if q_start < s < Q_end:
                    return q_start, Q_end
    return None


def strip_artifact(stream, remove_names):
    result = stream
    changed = True
    while changed:
        changed = False
        for m in re.finditer(r'/([A-Za-z0-9]+)\s+Do', result):
            name = m.group(1)
            if name not in remove_names:
                continue
            s = m.start()
            # 1) Artifact: /Type /Artifact ... BDC ... name Do ... EMC
            bdc = None
            for bm in re.finditer(r'\bBDC\b', result[:s]):
                if result.count('EMC', bm.end(), s) == 0:
                    bdc = bm.start()
            emc = None
            for em in re.finditer(r'\bEMC\b', result[s:]):
                emc = s + em.end()
                break
            if bdc is not None and emc is not None:
                result = result[:bdc] + result[emc:]
                changed = True
                break
            # 2) Fallback: matching q...Q graphics-state block around the Do
            pair = _enclosing_q(s, result)
            if pair is not None:
                a, b = pair
                result = result[:a] + result[b:]
                changed = True
                break
    return result


def remove_form_watermark(doc):
    """分层型首选无损法：删除含水印/推广的（含嵌套）XObject，正文图片毫发无损。"""
    total_wm = total_promo = modified = 0
    for pno in range(doc.page_count):
        p = doc[pno]
        xobjs = p.get_xobjects()
        if not xobjs:
            continue
        cx = p.get_contents()
        cstream = b"".join(doc.xref_stream(x) for x in cx) if isinstance(cx, list) else doc.xref_stream(cx)
        cstr = cstream.decode("latin-1", "replace")

        # 页面内容里直接引用的顶层 XObject 名称
        top_names = set(re.findall(r'/([A-Za-z0-9]+)\s+Do', cstr))
        name2xref = {name: xref for (xref, name, *rest) in xobjs}

        # 递归判定：顶层 XObject 自身或嵌套子 XObject 含水印/推广 → 移除顶层
        remove_names = set()
        for name in top_names:
            xref = name2xref.get(name)
            if xref is None:
                continue
            if _xobj_bad(doc, xref):
                remove_names.add(name)

        if not remove_names:
            continue

        # 计数（灰度=水印，含推广关键词=推广）
        for name in remove_names:
            xref = name2xref.get(name)
            if xref is None:
                continue
            try:
                st = doc.xref_stream(xref).decode("latin-1", "replace")
            except Exception:
                st = ""
            if is_gray_form(st):
                total_wm += 1
            elif any(kw in _xobj_stream_text(st) for kw in PROMO_HINTS):
                total_promo += 1
            else:
                total_wm += 1  # 嵌套灰水印：顶层本身非灰，按水印计

        # 逐 xref 应用 strip_artifact 并 update_stream（set_contents 在本版本抛 bad xref）。
        # 对页面直接持有的每个内容流 xref 单独更新——共享内容流时该 xref 被多次更新属幂等，无副作用。
        if isinstance(cx, list):
            for xr in cx:
                raw = doc.xref_stream(xr)
                new = strip_artifact(raw.decode("latin-1", "replace"), remove_names).encode("latin-1")
                doc.update_stream(xr, new)
        else:
            raw = doc.xref_stream(cx)
            new = strip_artifact(raw.decode("latin-1", "replace"), remove_names).encode("latin-1")
            doc.update_stream(cx, new)
        _remove_xobject_names(doc, p, remove_names)
        modified += 1
    return total_wm, total_promo, modified


# ====================== inline 文本 redact 兜底 ======================
PROMO_HINTS = ['入群', '有群', '付费', '助理', 'guaer', '98元', '198', '268', '一年有群',
               '公众号', '关注', '二维码', '加v', '加微', '微信']


def _decode_color(cint):
    if isinstance(cint, int):
        return ((cint >> 16) & 255, (cint >> 8) & 255, cint & 255)
    if isinstance(cint, (list, tuple)) and len(cint) >= 3:
        return (int(cint[0]), int(cint[1]), int(cint[2]))
    return None


def remove_inline_redact(doc):
    """LAYRED 兜底：遮盖含推广关键词的小字，以及浅灰/低不透明度的水印文字 span。"""
    total = 0
    for page_num in range(doc.page_count):
        page = doc[page_num]
        h = page.rect.height
        targets = []
        try:
            td = page.get_text("dict")
            for blk in td.get('blocks', []):
                if blk.get('type') != 0:
                    continue
                for line in blk.get('lines', []):
                    for span in line.get('spans', []):
                        text = span.get('text', '')
                        bbox = fitz.Rect(span['bbox'])
                        font_size = span.get('size', 10)
                        rgb = _decode_color(span.get('color'))
                        alpha = span.get('alpha')
                        remove = False
                        if any(kw in text for kw in PROMO_HINTS):
                            if font_size < 14 or bbox.y0 > h * 0.5:
                                remove = True
                        elif rgb is not None:
                            is_light = (abs(rgb[0] - rgb[1]) < 25 and abs(rgb[1] - rgb[2]) < 25
                                        and 90 < rgb[0] < 210)
                            low_op = isinstance(alpha, (int, float)) and 0 < alpha < 0.85
                            if is_light or low_op:
                                remove = True
                        if remove:
                            targets.append(bbox)
        except Exception:
            pass
        if targets:
            seen = set()
            for rect in targets:
                key = (round(rect.x0), round(rect.y0), round(rect.x1), round(rect.y1))
                if key not in seen:
                    seen.add(key)
                    page.add_redact_annot(rect, fill=(1, 1, 1))
            if seen:
                page.apply_redactions()
                total += len(seen)
    return total


# ====================== 分类 ======================
def classify(doc):
    # 关键修复：以「全文档」文本总量判断是否分层型，而非只看首页。
    # 只看首页会因「首页正文少但有水印」的真实文档被误判为扫描件，
    # 进而走像素栅格化路径毁掉文本层（见 memory 记录的像素法坑）。
    # 真扫描件（无 OCR 文本层）全文文本量≈0，仍会被正确判为 scanned。
    total_txt = 0
    fullpage = False
    for pg in doc:
        total_txt += len(pg.get_text().strip())
        for im in pg.get_images(full=True):
            for r in pg.get_image_rects(im[0]):
                if r.width > pg.rect.width * 0.8 and r.height > pg.rect.height * 0.8:
                    fullpage = True
                    break
            if fullpage:
                break
        if fullpage:
            break
    return 'layered' if (total_txt > 50 and not fullpage) else 'scanned'


# ====================== 像素法兜底（扫描件，自包含） ======================
def process_pixel_gray(input_path, output_path, zoom=2, gray_min=120, gray_max=240,
                       gray_diff=30, quality=80):
    """扫描件：灰度水印像素擦除（连通域保护图片），输出为图片页 PDF。"""
    try:
        import numpy as np
    except ImportError:
        raise RuntimeError("处理扫描件需 numpy，请先 pip install numpy")
    src = fitz.open(input_path)
    out = fitz.open()
    for page in src:
        rect = page.rect
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n).copy()
        if img.shape[2] >= 3:
            rgb = img[:, :, :3].astype(int)
            r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
            mask = (np.abs(r - g) < gray_diff) & (np.abs(g - b) < gray_diff) & (r > gray_min) & (r < gray_max)
            try:
                from scipy import ndimage
                lab, n = ndimage.label(mask)
                if n > 0:
                    sizes = ndimage.sum(np.ones_like(lab), lab, range(1, n + 1))
                    big = set(np.where(sizes > (0.01 * pix.width * pix.height))[0] + 1)
                    for v in big:
                        mask[lab == v] = False  # 保留大块（图片内容）
            except Exception:
                pass
            rgb[mask] = 255
            img[:, :, :3] = rgb.astype(np.uint8)
        # 编码为 JPEG 字节
        clean = img if img.shape[2] >= 3 else img[:, :, :3]
        try:
            from PIL import Image
            im = Image.fromarray(clean)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality)
            stream = buf.getvalue()
        except Exception:
            stream = pix.tobytes(output="png")  # 无 Pillow 时退化为 PNG（体积偏大）
        new_page = out.new_page(width=rect.width, height=rect.height)
        new_page.insert_image(rect, stream=stream)
    out.save(output_path, garbage=4, deflate=True)
    out.close()
    src.close()


# ====================== 主流程 ======================
def process_file(input_path, output_path=None, mode='auto', zoom=2, quality=80,
                 gray_min=120, gray_max=240, gray_diff=30):
    src = Path(input_path)
    if output_path is None:
        output_path = str(src.parent / f"{src.stem}_去水印.pdf")

    doc = fitz.open(input_path)
    src_mb = os.path.getsize(input_path) / 1024 / 1024
    kind = classify(doc)

    used = None
    if mode in ('auto', 'form'):
        wm, promo, pages = remove_form_watermark(doc)
        if wm or promo:
            doc.save(output_path, garbage=4, deflate=True)
            doc.close()
            used = f"Form XObject 无损删除 (水印{wm} 推广{promo} 共{pages}页)"
            out_mb = os.path.getsize(output_path) / 1024 / 1024
            _report(input_path, output_path, kind, used, src_mb, out_mb)
            return output_path

    if mode == 'auto':
        if kind == 'scanned':
            process_pixel_gray(input_path, output_path, zoom=zoom, gray_min=gray_min,
                               gray_max=gray_max, gray_diff=gray_diff, quality=quality)
            used = "像素法 (灰度, 扫描件)"
        else:
            redacts = remove_inline_redact(doc)
            doc.save(output_path, garbage=4, deflate=True)
            doc.close()
            used = f"inline redact 遮盖 ({redacts} 处)"
    elif mode in ('gray', 'color'):
        process_pixel_gray(input_path, output_path, zoom=zoom, gray_min=gray_min,
                           gray_max=gray_max, gray_diff=gray_diff, quality=quality)
        used = f"像素法 ({mode})"
    else:
        doc.close()
        raise ValueError(f"未知 mode: {mode}")

    out_mb = os.path.getsize(output_path) / 1024 / 1024
    _report(input_path, output_path, kind, used, src_mb, out_mb)
    return output_path


def _report(input_path, output_path, kind, used, src_mb, out_mb):
    flag = "OK" if out_mb <= src_mb * 1.5 else "⚠️ BIG!"
    return (f"  类型: {kind}\n  方法: {used}\n"
            f"  大小: {src_mb:.2f} MB → {out_mb:.2f} MB ({out_mb / src_mb:.2f}x) {flag}\n"
            f"  输出: {output_path}")


# ===========================================================================
# Quicker / CLI 入口
# ===========================================================================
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


def run_quicker():
    files = _get_files()
    pdfs = [f for f in files if f.lower().endswith(".pdf")]
    if not pdfs:
        _toast("未获取到 PDF（请在资源管理器选中 PDF 后触发动作）", "error")
        return
    ok = 0
    for p in pdfs:
        try:
            out = process_file(p)
            _toast("已去水印：%s" % os.path.basename(out), "success")
            ok += 1
        except Exception as e:
            _toast("失败：%s — %s" % (os.path.basename(p), e), "error")
            print("❌ %s: %s" % (p, e))
    _toast("去水印完成：%d/%d 成功" % (ok, len(pdfs)), "success" if ok == len(pdfs) else "error")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="PDF 去水印（Quicker 动作）")
    ap.add_argument("inputs", nargs="*", help="PDF 文件路径或目录")
    ap.add_argument("-o", "--output", help="输出路径")
    ap.add_argument("--mode", default='auto', choices=['auto', 'form', 'gray', 'color'])
    ap.add_argument("--quality", type=int, default=80)
    args = ap.parse_args()

    files = []
    for s in (args.inputs or _get_files()):
        p = Path(s)
        if p.is_dir():
            files += [str(x) for x in sorted(p.glob("*.pdf")) if "_去水印" not in x.name]
        elif s.lower().endswith(".pdf"):
            files.append(s)
    if not files:
        print("未找到待处理 PDF。")
    else:
        print("待处理: %d 个\n%s" % (len(files), "=" * 50))
        for f in files:
            print("\n▶ %s" % f)
            try:
                out = args.output or None
                if out and len(files) > 1 and os.path.isdir(args.inputs[0] if args.inputs else "."):
                    out = os.path.join(out, Path(f).stem + "_去水印.pdf")
                print(process_file(f, out, mode=args.mode, quality=args.quality))
            except Exception as e:
                print("  ❌ 失败: %s" % e)
        print("\n完成!")
