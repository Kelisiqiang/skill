#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
quicker_pdf_detect.py — Quicker「PDF 水印检测」动作（自包含）
=============================================================
用法：
  · 作为 Quicker「运行Python」动作：在资源管理器选中 PDF → 触发 → 自动检测并弹窗汇报
  · 作为命令行：python quicker_pdf_detect.py a.pdf b.pdf [--json]

覆盖四类检测逻辑：
  1. 背景层重复半透明文字/图案   → Form XObject 灰度填充 + 跨页重复聚合
  2. 正文上方无关重复元素         → /Artifact /Watermark 语义 + 页面流引用
  3. 固定位置浅色/低不透明度图形  → 文本层 span 低不透明度 + 灰度 RGB 判定
  4. 区分水印与正常页眉页脚       → /Header /Footer 语义 + 关键词白名单

依赖：PyMuPDF（pip install PyMuPDF）。numpy/scipy 仅扫描件像素兜底用（可选）。
"""
import os
import re
import sys
import json
import math
import argparse
from collections import defaultdict

import fitz  # PyMuPDF


# ---------------------------------------------------------------------------
# 常量与阈值
# ---------------------------------------------------------------------------
GRAY_LO = 0.15
GRAY_HI = 0.90
LIGHT_RGB_MIN = 90
LIGHT_RGB_MAX = 210
MIN_REP_PAGES = 3
REP_RATIO = 0.5
PROMO_KW = [
    "公众号", "关注", "微信", "入群", "加v", "助理", "付费", "二维码", "扫码",
    "有群", "米粒", "广积粮", "3030423182", "98元", "198", "268",
    "一年", "会员", "课程", "知识星球", "小报童", "知乎", "微博", "抖音", "小红书",
    "gua", "vx", "v信",
]
NORMAL_HF_KW = ["第", "页", "page", "—", "·", "│", "版权", "©", "copyright", "confidential"]


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def _decode_color(cint):
    if cint is None:
        return None
    if isinstance(cint, int):
        return ((cint >> 16) & 255, (cint >> 8) & 255, cint & 255)
    if isinstance(cint, (list, tuple)) and len(cint) >= 3:
        return (int(cint[0]), int(cint[1]), int(cint[2]))
    return None


def _is_gray_rgb(rgb, tol=25):
    if rgb is None:
        return False
    r, g, b = rgb
    return abs(r - g) < tol and abs(g - b) < tol


def _digits(s):
    return "".join(re.findall(r"\d", s or ""))


def _contains_promo(text):
    if not text:
        return False
    t = text.lower()
    return any(kw.lower() in t for kw in PROMO_KW)


def _looks_like_normal_header(text):
    if not text:
        return False
    t = text.strip().lower()
    if re.fullmatch(r"[\d\s/—·|第页p\.]*", t) and any(ch.isdigit() for ch in t):
        return True
    return any(kw in t for kw in NORMAL_HF_KW) and not _contains_promo(text)


def _area_of(bbox, page_h):
    if not bbox or not page_h:
        return "unknown"
    cy = (bbox[1] + bbox[3]) / 2.0
    rel = cy / page_h
    if rel < 0.12:
        return "header"
    if rel > 0.88:
        return "footer"
    if 0.30 < rel < 0.70:
        return "center"
    return "side"


def _xobject_text_hint(stream):
    if not stream:
        return ""
    ms = re.findall(r"\((.*?)\)\s*Tj", stream)
    if not ms:
        ms = re.findall(r"\[(.*?)\]\s*TJ", stream)
    return " ".join(m for m in ms if m.strip())[:120]


def _is_tiled_in_stream(snippet):
    if not snippet:
        return False
    return len(re.findall(r"\(.*?\)\s*Tj", snippet)) > 1


def _cm_angle(page, doc, name):
    try:
        xr = page.get_contents()
        if isinstance(xr, list):
            xr = xr[0]
        s = doc.xref_stream(xr)
        if isinstance(s, bytes):
            s = s.decode("latin-1", "replace")
        m = re.search(
            r"([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+([\d.\-]+)\s+"
            r"([\d.\-]+)\s+([\d.\-]+)\s+cm\s*/" + re.escape(name) + r"\s+Do",
            s,
        )
        if not m:
            return 0.0
        a, b = float(m.group(1)), float(m.group(2))
        if abs(a) < 1e-6 and abs(b) < 1e-6:
            return 0.0
        return round(math.degrees(math.atan2(b, a)), 1)
    except Exception:
        return 0.0


def _artifact_subtype(page, doc, name):
    try:
        xr = page.get_contents()
        if isinstance(xr, list):
            xr = xr[0]
        s = doc.xref_stream(xr)
        if isinstance(s, bytes):
            s = s.decode("latin-1", "replace")
        idx = s.find("/%s Do" % name)
        if idx < 0:
            return None
        back = s[max(0, idx - 500):idx]
        if "/Watermark" in back:
            return "Watermark"
        if "/Header" in back:
            return "Header"
        if "/Footer" in back:
            return "Footer"
        return None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 单页分析
# ---------------------------------------------------------------------------
def _analyze_xobjects(doc, page, pno, page_h):
    out = []
    try:
        xos = page.get_xobjects()
    except Exception:
        return out
    for xo in xos:
        if not isinstance(xo, (list, tuple)) or len(xo) < 2:
            continue
        xref = xo[0]
        name = xo[1]
        bbox = xo[3] if len(xo) > 3 else None
        try:
            obj = doc.xref_object(xref)
        except Exception:
            continue
        if "/Form" not in obj:
            continue
        try:
            stream = doc.xref_stream(xref)
            if isinstance(stream, bytes):
                stream = stream.decode("latin-1", "replace")
        except Exception:
            stream = ""

        color = None
        is_gray_light = False
        m = re.search(r"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+rg", stream)
        if m:
            r, g, b = float(m.group(1)), float(m.group(2)), float(m.group(3))
            color = [round(r, 3), round(g, 3), round(b, 3)]
            if _is_gray_rgb((r, g, b), tol=0.08) and GRAY_LO < g < GRAY_HI:
                is_gray_light = True

        ca = re.search(r"/ca\s+([\d.]+)", stream) or re.search(r"/CA\s+([\d.]+)", obj)
        explicit_opacity = float(ca.group(1)) if ca else None

        subtype = _artifact_subtype(page, doc, name)
        angle = _cm_angle(page, doc, name)
        area = _area_of(bbox, page_h) if bbox else "unknown"
        text_hint = _xobject_text_hint(stream)
        clean_hint = re.sub(r"<[^>]*>", "", text_hint)

        out.append({
            "name": name, "xref": xref, "color": color,
            "is_gray_light": is_gray_light, "explicit_opacity": explicit_opacity,
            "subtype": subtype, "bbox": list(bbox) if bbox else None, "area": area,
            "angle": angle, "text": text_hint, "digits": _digits(clean_hint),
            "pno": pno, "stream": stream[:600],
        })
    return out


def _analyze_text(doc, page, pno, page_h):
    out = []
    try:
        td = page.get_text("dict")
    except Exception:
        return out
    for blk in td.get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            for sp in ln.get("spans", []):
                rgb = _decode_color(sp.get("color"))
                alpha = sp.get("alpha")
                if rgb is None:
                    continue
                is_light = _is_gray_rgb(rgb) and LIGHT_RGB_MIN < rgb[0] < LIGHT_RGB_MAX
                low_op = isinstance(alpha, (int, float)) and 0 < alpha < 0.85
                if not (is_light or low_op):
                    continue
                out.append({
                    "text": sp.get("text", ""), "rgb": list(rgb), "alpha": alpha,
                    "bbox": list(sp.get("bbox", [])), "area": _area_of(sp.get("bbox"), page_h),
                    "pno": pno, "is_light": is_light, "low_opacity": low_op,
                    "digits": _digits(sp.get("text", "")),
                })
    return out


def _analyze_pixel(page, page_h, page_w):
    try:
        import numpy as np
        from scipy import ndimage
    except Exception:
        return {"has_pattern": False, "reason": "numpy/scipy 不可用"}
    try:
        z = 1.5
        pix = page.get_pixmap(matrix=fitz.Matrix(z, z))
        if pix.n < 3:
            return {"has_pattern": False}
        arr = np.frombuffer(pix.samples, dtype=np.uint8)
        arr = arr.reshape(pix.height, pix.width, pix.n)[:, :, :3].astype(int)
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        mask = (abs(r - g) < 30) & (abs(g - b) < 30) & (r > 120) & (r < 235)
        frac = float(mask.mean())
        if frac < 0.004:
            return {"has_pattern": False, "fraction": frac}
        lab, n = ndimage.label(mask)
        if n == 0:
            return {"has_pattern": False, "fraction": frac}
        coords = np.argwhere(lab > 0)
        y0, x0 = coords.min(0)
        y1, x1 = coords.max(0)
        bbox_page = [x0 / z, y0 / z, x1 / z, y1 / z]
        comp_sizes = ndimage.sum(np.ones_like(lab), lab, range(1, n + 1))
        big = int((comp_sizes > (0.0008 * pix.width * pix.height)).sum())
        return {
            "has_pattern": True, "fraction": round(frac, 4), "components": int(n),
            "tiled": int(n) > 8, "bbox": [round(v, 1) for v in bbox_page],
        }
    except Exception as e:
        return {"has_pattern": False, "reason": str(e)}


# ---------------------------------------------------------------------------
# 分类决策
# ---------------------------------------------------------------------------
def _classify(el):
    subtype = el.get("subtype")
    area = el.get("area")
    is_gray = el.get("is_gray_light", False)
    angle = el.get("angle", 0.0) or 0.0
    rotated = abs(angle) > 5
    promo = el.get("promo_hit", False)
    normal_hf = el.get("normal_hf_hit", False)
    in_margin = area in ("header", "footer") or subtype in ("Header", "Footer")

    if subtype == "Watermark":
        return "watermark"
    if in_margin:
        if promo:
            return "promo"
        if normal_hf:
            return "normal_header_footer"
        return "graphic"
    if (is_gray or rotated) and area in ("center", "side", "unknown"):
        return "watermark"
    if is_gray and promo:
        return "promo"
    return "graphic"


# ---------------------------------------------------------------------------
# 跨页聚合
# ---------------------------------------------------------------------------
def _aggregate_xobjects(xobj_all, total_pages, page_texts, readable_map):
    groups = defaultdict(list)
    for x in xobj_all:
        sig = (
            (x.get("text") or "")[:30],
            tuple(x.get("color") or (None, None, None)),
            x.get("subtype"), x.get("area"),
        )
        groups[sig].append(x)

    result = []
    for sig, items in groups.items():
        rep = items[0]
        pages_set = {it["pno"] for it in items}
        cnt = len(pages_set)
        txt = rep.get("text", "")
        page_has_promo = any(_contains_promo(page_texts[it["pno"]]) for it in items
                             if it["pno"] < len(page_texts))
        rep["promo_hit"] = page_has_promo or _contains_promo(txt)
        rep["normal_hf_hit"] = _looks_like_normal_header(txt)
        d = rep.get("digits", "")
        if d and d in readable_map:
            txt = readable_map[d]
            rep["text"] = txt
        wtype = _classify(rep)
        tiled = _is_tiled_in_stream(rep.get("stream", ""))
        repeated = cnt >= max(MIN_REP_PAGES, int(REP_RATIO * total_pages))

        op = rep.get("explicit_opacity")
        translucent = rep.get("is_gray_light", False)
        area = rep.get("area")
        angle = rep.get("angle", 0.0) or 0.0
        if wtype == "watermark" and abs(angle) > 5:
            area = "center"
        if wtype == "promo" and ("<" in txt or ">" in txt):
            region = "页眉" if area == "header" else ("页脚" if area == "footer" else "页边")
            txt = region + "推广文字（公众号/二维码等）"

        result.append({
            "source": "xobject", "name": rep.get("name"), "type": wtype,
            "is_watermark": wtype in ("watermark",), "is_promo": wtype == "promo",
            "subtype_tag": rep.get("subtype"), "color": rep.get("color"),
            "opacity": op, "translucent": translucent, "rotation_deg": angle,
            "position": {"area": area, "bbox": rep.get("bbox")},
            "content": txt if txt else "(图案/图片)", "digits": rep.get("digits", ""),
            "repetition": {
                "appears_on_pages": cnt, "total_pages": total_pages,
                "repeated_across_pages": repeated,
                "pattern": "tiled" if tiled else ("per-page" if cnt > 1 else "single"),
            },
            "confidence": 0.97 if rep.get("subtype") == "Watermark"
                          else (0.92 if translucent else (0.7 if wtype == "promo" else 0.5)),
        })
    return result


def _aggregate_text(text_all, total_pages, xobj_digits_set):
    groups = defaultdict(list)
    for t in text_all:
        groups[(t.get("text") or "").strip()].append(t)

    result = []
    for txt, items in groups.items():
        if not txt:
            continue
        rep = items[0]
        pages_set = {it["pno"] for it in items}
        cnt = len(pages_set)
        if cnt < max(2, int(0.3 * total_pages)):
            continue
        d = rep.get("digits", "")
        if d and any(d in xd for xd in xobj_digits_set if xd):
            continue
        rep["promo_hit"] = _contains_promo(txt)
        rep["normal_hf_hit"] = _looks_like_normal_header(txt)
        el = {
            "subtype": None, "area": rep.get("area"),
            "is_gray_light": rep.get("is_light", False), "angle": 0.0,
            "promo_hit": rep["promo_hit"], "normal_hf_hit": rep["normal_hf_hit"],
        }
        wtype = _classify(el)
        if wtype in ("graphic", "normal_header_footer"):
            if wtype == "normal_header_footer":
                result.append({
                    "source": "text-layer", "type": wtype, "is_watermark": False,
                    "is_promo": False, "content": txt, "position": {"area": rep.get("area")},
                    "repetition": {"appears_on_pages": cnt, "total_pages": total_pages},
                    "confidence": 0.5,
                })
            continue
        result.append({
            "source": "text-layer", "type": wtype, "is_watermark": wtype == "watermark",
            "is_promo": wtype == "promo", "color": rep.get("rgb"), "opacity": None,
            "translucent": rep.get("is_light", False) or rep.get("low_opacity", False),
            "rotation_deg": 0.0,
            "position": {"area": rep.get("area"), "sample_bbox": rep.get("bbox")},
            "content": txt,
            "repetition": {
                "appears_on_pages": cnt, "total_pages": total_pages,
                "repeated_across_pages": cnt >= max(2, int(0.3 * total_pages)),
                "pattern": "fixed-position" if len({it.get("area") for it in items}) <= 2 else "scattered",
            },
            "confidence": 0.85 if (rep.get("is_light") or rep.get("low_opacity")) else 0.6,
        })
    return result


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------
def detect_watermark(path, sample=None):
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    doc = fitz.open(path)
    total = doc.page_count
    page_idx = list(range(total)) if sample is None else list(range(min(sample, total)))

    xobj_all, text_all, pixel_all = [], [], []
    page_texts = []
    text_len_total = 0
    for pno in page_idx:
        page = doc[pno]
        ph = page.rect.height
        xobj_all.extend(_analyze_xobjects(doc, page, pno, ph))
        text_all.extend(_analyze_text(doc, page, pno, ph))
        pixel_all.append(_analyze_pixel(page, ph, page.rect.width))
        pt = page.get_text()
        page_texts.append(pt)
        text_len_total += len(pt)
    doc.close()

    n_pages = len(page_idx)
    avg_text = (text_len_total / n_pages) if n_pages else 0
    is_scanned = avg_text < 20

    readable_map = {}
    for t in text_all:
        d = t.get("digits", "")
        if d and t.get("text"):
            readable_map.setdefault(d, t["text"])

    xobj_groups = _aggregate_xobjects(xobj_all, total, page_texts, readable_map)
    xobj_digits_set = {g.get("digits", "") for g in xobj_groups}
    text_groups = _aggregate_text(text_all, total, xobj_digits_set)

    watermarks = []
    normal_hf = []
    for g in xobj_groups + text_groups:
        if g["type"] == "normal_header_footer":
            normal_hf.append(g)
        elif g["type"] in ("watermark", "promo"):
            watermarks.append(g)

    pixel_hits = [p for p in pixel_all if p.get("has_pattern")]
    pixel_items = []
    if pixel_hits and not watermarks and is_scanned:
        repeated = len(pixel_hits) >= max(MIN_REP_PAGES, int(REP_RATIO * total))
        tiled = any(p.get("tiled") for p in pixel_hits)
        rep_p = pixel_hits[0]
        pixel_items.append({
            "source": "pixel", "type": "watermark", "is_watermark": True, "is_promo": False,
            "color": [200, 200, 200], "opacity": None, "translucent": True,
            "rotation_deg": 0.0, "position": {"area": "background", "bbox": rep_p.get("bbox")},
            "content": "(灰度平铺图案)",
            "repetition": {
                "appears_on_pages": len(pixel_hits), "total_pages": total,
                "repeated_across_pages": repeated, "pattern": "tiled" if tiled else "per-page",
            }, "confidence": 0.8,
        })
        watermarks.extend(pixel_items)

    has_watermark = any(w["is_watermark"] for w in watermarks)
    has_promo = any(w["is_promo"] for w in watermarks)

    conf = 0.0
    for w in watermarks:
        conf = max(conf, w.get("confidence", 0))
    if not watermarks:
        conf = 1.0 if not pixel_hits else 0.8

    summary = _build_summary(watermarks, normal_hf, total, n_pages)
    return {
        "file": os.path.abspath(path),
        "has_watermark": has_watermark or has_promo or bool(pixel_items),
        "has_promo": has_promo, "confidence": round(conf, 2),
        "page_count": total, "analyzed_pages": n_pages,
        "doc_type": "scanned" if is_scanned else "layered",
        "watermarks": watermarks, "normal_header_footer": normal_hf, "summary": summary,
    }


def _build_summary(watermarks, normal_hf, total, n_pages):
    if not watermarks and not normal_hf:
        return "未检测到水印或覆盖物（判定为无水印）。"
    lines = []
    wm = [w for w in watermarks if w["is_watermark"]]
    pr = [w for w in watermarks if w["is_promo"]]
    if wm:
        lines.append("检测到水印（%d 种）：" % len(wm))
        for w in wm:
            lines.append("  • " + _describe(w))
    if pr:
        lines.append("检测到推广覆盖物（%d 种，非正文、建议去除）：" % len(pr))
        for w in pr:
            lines.append("  • " + _describe(w))
    if normal_hf:
        names = sorted({h.get("content", "")[:24] for h in normal_hf if h.get("content")})
        if names:
            lines.append("正常页眉/页脚（已排除，非水印）：%s" % "、".join(names))
    return "\n".join(lines)


def _describe(w):
    t = w.get("type")
    src = w.get("source")
    content = (w.get("content") or "").strip() or "(图案/图片)"
    pos = w.get("position", {})
    area = pos.get("area")
    rep = w.get("repetition", {})
    op = w.get("opacity")
    op_s = (" 不透明度=%.2f" % op) if isinstance(op, (int, float)) else ""
    trans = " 半透明" if w.get("translucent") else ""
    rot = w.get("rotation_deg") or 0
    rot_s = (" 旋转%d°" % rot) if abs(rot) > 1 else ""
    return "[%s/%s] 内容=%r 位置=%s 重复=%s(%d/%d页)%s%s%s" % (
        t, src, content[:40], area, rep.get("pattern"), rep.get("appears_on_pages", 0),
        rep.get("total_pages", 0), op_s, trans, rot_s,
    )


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


def _set_text(t):
    try:
        context.SetText(t)
    except Exception:
        pass


def _format_report(r):
    lines = []
    lines.append("文件: %s" % r["file"])
    lines.append("页码: %d（分析 %d 页）  类型: %s" % (r["page_count"], r["analyzed_pages"], r["doc_type"]))
    lines.append("结论: %s" % ("含推广覆盖物" if r["has_promo"] else ("含水印" if r["has_watermark"] else "无水印")))
    lines.append("置信度: %.2f" % r["confidence"])
    lines.append("")
    lines.append(r["summary"])
    return "\n".join(lines)


def run_quicker():
    files = _get_files()
    pdfs = [f for f in files if f.lower().endswith(".pdf")]
    if not pdfs:
        _toast("未获取到 PDF（请在资源管理器选中 PDF 后触发动作）", "error")
        return
    reports = []
    wm_count = 0
    for p in pdfs:
        try:
            r = detect_watermark(p)
        except Exception as e:
            reports.append("❌ %s\n   %s" % (p, e))
            continue
        reports.append(_format_report(r))
        if r["has_watermark"] or r["has_promo"]:
            wm_count += 1
    full = "\n\n" + "=" * 50 + "\n\n".join(reports)
    _set_text(full)
    _toast("检测完成：%d/%d 个文件含水印/推广" % (wm_count, len(pdfs)),
           "success" if wm_count == 0 else "error")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="PDF 水印自动检测（Quicker 动作）")
    ap.add_argument("inputs", nargs="*", help="PDF 文件路径")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    ap.add_argument("--sample", type=int, default=None, help="仅分析前 N 页")
    args = ap.parse_args()
    files = args.inputs or _get_files()
    for p in files:
        if not p.lower().endswith(".pdf"):
            continue
        try:
            r = detect_watermark(p, sample=args.sample)
        except Exception as e:
            print("检测失败: %s" % e)
            continue
        if args.json:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        else:
            print(_format_report(r))
            print("-" * 50)
