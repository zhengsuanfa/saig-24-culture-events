"""Deterministic poster / report / plan rendering.

The poster is described once as a list of drawing operations in a 1240×1754
(A4 @150 dpi) coordinate space and executed by two backends: Pillow (PNG) and
ReportLab (vector PDF, A4). Title, date, place and QR are laid out by code, not
by an image model. Every text op is checked against the font's cmap (no tofu /
missing glyphs) and against the print-safe margin before anything is written.
Fonts: Noto Serif SC / Noto Sans SC, SIL Open Font License 1.1.
"""
from __future__ import annotations

import io
import math
from functools import lru_cache
from typing import Dict, List, Optional, Sequence, Tuple

import qrcode
from PIL import Image, ImageDraw, ImageFont

from ..config import ASSETS, get_settings


def _org() -> str:
    return get_settings().org_name


# Poster art assets. `place`: the asset shows that place (a street sign), so it may only be used for an event
# held there; `None` = generic. The model picks one by key (validated); the rules fallback matches `place`.
POSTER_ART = {
    "street": {"label": "黎黄陂路街景与复古录音机插画（画面里有「黎黄陂路」路牌）", "place": "黎黄陂"},
    "waveform": {"label": "抽象声波图形（通用，不含地名）", "place": None},
}

FONT_DIR = ASSETS / "fonts"
FONTS = {
    "serif_black": "NotoSerifSC-Black.ttf",
    "serif_semi": "NotoSerifSC-SemiBold.ttf",
    "sans": "NotoSansSC-Regular.ttf",
    "sans_bold": "NotoSansSC-Bold.ttf",
}
W, H = 1240, 1754
SAFE = 60  # px at 150 dpi ≈ 10 mm print-safe margin
A4 = (595.2756, 841.8898)

INK = "#123F37"
TEAL = "#127A68"
TEAL_DARK = "#0F5F52"
PAPER = "#F7EFE2"
GOLD = "#C9A87C"
ORANGE = "#E8692C"
MUTED = "#5B6B66"


class RenderError(Exception):
    pass


def font_path(key: str) -> str:
    p = FONT_DIR / FONTS[key]
    if not p.exists():
        raise RenderError(f"字体文件缺失：{p.name}（运行 scripts/init.sh 或 python scripts/fetch_fonts.py）")
    return str(p)


def fonts_ready() -> Tuple[bool, str]:
    missing = [f for f in FONTS.values() if not (FONT_DIR / f).exists()]
    return (not missing, "Noto Serif/Sans SC（OFL-1.1）已就绪" if not missing else f"缺少字体：{', '.join(missing)}")


@lru_cache(maxsize=8)
def cmap(key: str) -> frozenset:
    from fontTools.ttLib import TTFont
    f = TTFont(font_path(key), lazy=True)
    return frozenset(f.getBestCmap().keys())


@lru_cache(maxsize=64)
def pil_font(key: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(font_path(key), size)


def missing_glyphs(text: str, key: str) -> List[str]:
    cm = cmap(key)
    return sorted({ch for ch in text if not ch.isspace() and ord(ch) not in cm})


def text_width(text: str, key: str, size: int, spacing: float = 0) -> float:
    return pil_font(key, size).getlength(text) + spacing * max(0, len(text) - 1)


def fit_size(text: str, key: str, max_size: int, max_width: float, min_size: int = 18, spacing_ratio: float = 0) -> int:
    size = max_size
    while size > min_size and text_width(text, key, size, size * spacing_ratio) > max_width:
        size -= 2
    return size


def wrap(text: str, key: str, size: int, max_width: float, max_lines: int = 3) -> List[str]:
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if text_width(cur + ch, key, size) > max_width and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][:-1] + "…"
    return lines


# ---- scene ------------------------------------------------------------------

Op = tuple


def qr_image(url: str, px: int) -> Image.Image:
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=2)
    q.add_data(url)
    q.make(fit=True)
    img = q.make_image(fill_color="black", back_color="white").convert("RGB")
    return img.resize((px, px), Image.NEAREST)


def qr_png(url: str) -> bytes:
    buf = io.BytesIO()
    qr_image(url, 600).save(buf, "PNG")
    return buf.getvalue()


def poster_scene(info: dict) -> List[Op]:
    """info: title_main, title_sub, date_line, location, fee_line, register_url, art (POSTER_ART key),
    cta (banner line), org/footer (default: ORG_NAME / ORG_FOOTER settings)."""
    ops: List[Op] = [("rect", 0, 0, W, H, PAPER, None, 0, 0),
                     ("rect", 34, 34, W - 68, H - 68, None, GOLD, 4, 18),
                     ("rect", 50, 50, W - 100, H - 100, None, GOLD, 1.5, 12)]
    # logo row
    org = info.get("org") or _org()
    osz = 46
    ow = text_width(org, "serif_semi", osz)
    cx = W / 2 + 30
    ops += [("line", 250, 122, cx - ow / 2 - 90, 122, TEAL, 2), ("line", cx + ow / 2 + 40, 122, W - 250, 122, TEAL, 2)]
    vx = cx - ow / 2 - 44
    ops += [("circle", vx, 118, 28, TEAL, None, 0), ("circle", vx, 118, 17, None, PAPER, 2), ("circle", vx, 118, 6, PAPER, None, 0)]
    ops.append(("text", cx, 136, org, "serif_semi", osz, TEAL_DARK, "m", 0))
    # title: one line when it fits at a readable size, otherwise two lines (broken at a separator)
    t = info["title_main"]
    tmax = W - 2 * SAFE - 120
    tsz = fit_size(t, "serif_black", 168, tmax, 60)
    if text_width(t, "serif_black", 96) <= tmax or text_width(t, "serif_black", tsz) <= tmax and tsz >= 96:
        lines, ys = [t], [330]
    else:
        lines = split_title_lines(t)
        tsz = min(fit_size(ln, "serif_black", 88, tmax, 56) for ln in lines)
        ys = [176 + tsz, 176 + tsz + round(tsz * 1.14)]
    for ln, ty in zip(lines, ys):
        ops.append(("text", W / 2, ty, ln, "serif_black", tsz, INK, "m", 0))
    tw = text_width(lines[-1], "serif_black", tsz)
    x0 = W / 2 - tw / 2
    sy = 368 if len(lines) == 1 else ys[-1] + 30
    pts = [(x0 - 10 + i * (tw * 0.42) / 20, sy - 14 * math.sin(math.pi * i / 20)) for i in range(21)]
    ops.append(("poly", pts, ORANGE, 7))
    sub = info.get("title_sub") or ""
    if sub:
        ssz = fit_size(sub, "serif_semi", 58 if len(lines) == 1 else 46, W - 2 * SAFE - 260, 28, 0.3)
        sw = text_width(sub, "serif_semi", ssz, ssz * 0.3)
        ops.append(("text", W / 2, 452 if len(lines) == 1 else 466, sub, "serif_semi", ssz, "#1F4A43", "m", ssz * 0.3))
        ops += [("line", W / 2 - sw / 2 - 90, 434, W / 2 - sw / 2 - 30, 434, "#1F4A43", 2),
                ("line", W / 2 + sw / 2 + 30, 434, W / 2 + sw / 2 + 90, 434, "#1F4A43", 2)]
    # art: street illustration (place-bound asset) or generic generated sound-wave art
    if info.get("art") == "street":
        ops.append(("image", "street", 64, 500, W - 128, int((W - 128) * 368 / 911)))
    else:
        ops.append(("rect", 64, 500, W - 128, 488, "#E7F1EC", None, 0, 24))
        for i in range(56):
            x = 110 + i * 18.5
            hgt = 40 + 160 * abs(math.sin(i * 0.55)) * (0.6 + 0.4 * math.cos(i * 0.17))
            ops.append(("line", x, 744 - hgt / 2, x, 744 + hgt / 2, TEAL if i % 3 else ORANGE, 8))
    # info block
    y = 1072
    rows = [("cal", info["date_line"]), ("pin", info["location"]), ("tic", info["fee_line"])]
    max_w = 880 - 170
    for i, (icon, text) in enumerate(rows):
        key = "sans_bold" if i == 0 else "sans"
        size = fit_size(text, key, 46 if i == 0 else 40, max_w, 30)
        lines = [text]
        if text_width(text, key, size) > max_w:  # wrap long facts instead of shrinking them unreadably
            size = 30
            lines = wrap(text, key, size, max_w, max_lines=3)
            if "".join(lines) != text:
                raise RenderError(f"文字过长无法在海报安全区内完整排版：{text[:20]}…")
        ops += icon_ops(icon, 130, y - 14)
        for j, ln in enumerate(lines):
            ops.append(("text", 176, y + j * 40, ln, key, size, INK, "l", 0))
        y += (len(lines) - 1) * 40
        if i < 2:
            ops.append(("line", 120, y + 34, 880, y + 34, "#D8C7AE", 1.5))
        y += 96
    # QR
    ops.append(("rect", 912, 1006, 260, 260, "#FFFFFF", GOLD, 2, 12))
    ops.append(("image", "qr", 922, 1016, 240, 240))
    ops.append(("text", 1042, 1310, "扫码报名", "sans_bold", 34, TEAL_DARK, "m", 0))
    # CTA banner
    ops.append(("rect", 150, 1370, W - 300, 96, TEAL, TEAL_DARK, 3, 48))
    cta = info.get("cta") or "扫码进入报名页 · 每人限报 1 位"
    ops.append(("text", W / 2, 1432, cta, "sans_bold", fit_size(cta, "sans_bold", 40, W - 380, 24), "#FFFFFF", "m", 0))
    url = info["register_url"]
    ops.append(("text", W / 2, 1530, url, "sans", fit_size(url, "sans", 28, W - 2 * SAFE - 80, 14), MUTED, "m", 0))
    note = "报名信息仅用于本次活动签到与通知，活动结束后按期删除"
    ops.append(("text", W / 2, 1598, note, "sans", fit_size(note, "sans", 28, W - 2 * SAFE - 80, 14), MUTED, "m", 0))
    foot = info.get("footer") or get_settings().org_footer
    ops.append(("text", W / 2, 1662, foot, "sans", 26, MUTED, "m", 0))
    return ops


TITLE_BREAKS = "·•｜|—-：: "


def split_title_lines(t: str) -> List[str]:
    """Two poster title lines: break at the separator closest to the middle (dropping it), else after a
    closing quote/bracket, else in the middle. Never splits inside a quoted phrase when avoidable."""
    mid = len(t) / 2
    cands = [i for i, ch in enumerate(t) if ch in TITLE_BREAKS and 0 < i < len(t) - 1]
    if cands:
        i = min(cands, key=lambda k: abs(k - mid))
        return [t[:i].strip(), t[i + 1:].strip()]
    closers = [i + 1 for i, ch in enumerate(t) if ch in "”」』）)》" and 1 < i + 1 < len(t)]
    if closers:
        i = min(closers, key=lambda k: abs(k - mid))
        return [t[:i], t[i:]]
    i = int(round(mid))
    return [t[:i], t[i:]]


def icon_ops(kind: str, x: float, y: float) -> List[Op]:
    c = TEAL
    if kind == "cal":
        return [("rect", x - 20, y - 18, 40, 38, None, c, 3.5, 6), ("line", x - 20, y - 6, x + 20, y - 6, c, 3.5),
                ("line", x - 10, y - 26, x - 10, y - 14, c, 3.5), ("line", x + 10, y - 26, x + 10, y - 14, c, 3.5)]
    if kind == "pin":
        return [("circle", x, y - 6, 18, None, c, 3.5), ("circle", x, y - 6, 6, c, None, 0),
                ("poly", [(x - 14, y + 6), (x, y + 26), (x + 14, y + 6)], c, 3.5)]
    return [("rect", x - 22, y - 14, 44, 30, None, c, 3.5, 6), ("line", x - 6, y - 14, x - 6, y + 16, c, 2.5)]


def check_scene(ops: Sequence[Op]) -> List[str]:
    problems = []
    for op in ops:
        if op[0] != "text":
            continue
        _, x, y, text, key, size, _c, align, spacing = op
        miss = missing_glyphs(text, key)
        if miss:
            problems.append(f"缺字 {''.join(miss)}（{text}）")
        w = text_width(text, key, int(size), spacing)
        left = x if align == "l" else x - w / 2 if align == "m" else x - w
        if left < SAFE - 0.5 or left + w > W - SAFE + 0.5 or y - size < SAFE or y > H - SAFE:
            problems.append(f"越出安全边距：{text[:16]}")
    return problems


def _images(info: dict) -> Dict[str, Image.Image]:
    imgs = {"qr": qr_image(info["register_url"], 480)}
    if info.get("art") == "street":
        imgs["street"] = Image.open(ASSETS / "img" / "poster-street.png").convert("RGB")
    return imgs


def render_png(ops: Sequence[Op], imgs: Dict[str, Image.Image]) -> bytes:
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    for op in ops:
        k = op[0]
        if k == "rect":
            _, x, y, w, h, fill, stroke, sw, r = op
            d.rounded_rectangle([x, y, x + w, y + h], radius=r, fill=fill, outline=stroke, width=int(round(sw)) if stroke else 0)
        elif k == "line":
            _, x1, y1, x2, y2, col, sw = op
            d.line([(x1, y1), (x2, y2)], fill=col, width=int(round(sw)))
        elif k == "circle":
            _, cx, cy, r, fill, stroke, sw = op
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=stroke, width=int(round(sw)) if stroke else 0)
        elif k == "poly":
            _, pts, col, sw = op
            d.line(pts, fill=col, width=int(round(sw)), joint="curve")
        elif k == "image":
            _, name, x, y, w, h = op
            src = imgs[name].resize((int(w), int(h)), Image.LANCZOS if name != "qr" else Image.NEAREST)
            im.paste(src, (int(x), int(y)))
        elif k == "text":
            _, x, y, text, key, size, col, align, spacing = op
            f = pil_font(key, int(size))
            if spacing:
                total = text_width(text, key, int(size), spacing)
                cx = x - total / 2 if align == "m" else x
                for ch in text:
                    d.text((cx, y), ch, font=f, fill=col, anchor="ls")
                    cx += f.getlength(ch) + spacing
            else:
                d.text((x, y), text, font=f, fill=col, anchor={"l": "ls", "m": "ms", "r": "rs"}[align])
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True, dpi=(150, 150))
    return buf.getvalue()


@lru_cache(maxsize=1)
def _register_pdf_fonts() -> bool:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for key in FONTS:
        pdfmetrics.registerFont(TTFont(key, font_path(key)))
    return True


def render_pdf(ops: Sequence[Op], imgs: Dict[str, Image.Image], title: str) -> bytes:
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    _register_pdf_fonts()
    s = A4[0] / W
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, pageCompression=1)
    c.setTitle(title)
    c.setAuthor(_org())
    c.setSubject("活动海报")
    Y = lambda y: A4[1] - y * s  # noqa: E731
    for op in ops:
        k = op[0]
        if k == "rect":
            _, x, y, w, h, fill, stroke, sw, r = op
            if fill:
                c.setFillColor(fill)
            if stroke:
                c.setStrokeColor(stroke)
                c.setLineWidth(sw * s)
            c.roundRect(x * s, Y(y + h), w * s, h * s, r * s, stroke=1 if stroke else 0, fill=1 if fill else 0)
        elif k == "line":
            _, x1, y1, x2, y2, col, sw = op
            c.setStrokeColor(col)
            c.setLineWidth(sw * s)
            c.setLineCap(1)
            c.line(x1 * s, Y(y1), x2 * s, Y(y2))
        elif k == "circle":
            _, cx, cy, r, fill, stroke, sw = op
            if fill:
                c.setFillColor(fill)
            if stroke:
                c.setStrokeColor(stroke)
                c.setLineWidth(sw * s)
            c.circle(cx * s, Y(cy), r * s, stroke=1 if stroke else 0, fill=1 if fill else 0)
        elif k == "poly":
            _, pts, col, sw = op
            c.setStrokeColor(col)
            c.setLineWidth(sw * s)
            c.setLineCap(1)
            c.setLineJoin(1)
            p = c.beginPath()
            p.moveTo(pts[0][0] * s, Y(pts[0][1]))
            for px, py in pts[1:]:
                p.lineTo(px * s, Y(py))
            c.drawPath(p, stroke=1, fill=0)
        elif k == "image":
            _, name, x, y, w, h = op
            src = imgs[name]
            if name == "street":
                src = src.resize((int(w * 1.2), int(h * 1.2)), Image.LANCZOS)
            c.drawImage(ImageReader(src), x * s, Y(y + h), w * s, h * s)
        elif k == "text":
            _, x, y, text, key, size, col, align, spacing = op
            c.setFillColor(col)
            c.setFont(key, size * s)
            if spacing:
                total = text_width(text, key, int(size), spacing)
                cx = x - total / 2 if align == "m" else x
                # Tc (char spacing) is graphics state and outlives BT/ET: isolate it with q/Q,
                # otherwise every later line inherits this letter spacing.
                c.saveState()
                t = c.beginText(cx * s, Y(y))
                t.setFont(key, size * s)
                t.setCharSpace(spacing * s)
                t.textOut(text)
                t.setCharSpace(0)
                c.drawText(t)
                c.restoreState()
            elif align == "m":
                c.drawCentredString(x * s, Y(y), text)
            elif align == "r":
                c.drawRightString(x * s, Y(y), text)
            else:
                c.drawString(x * s, Y(y), text)
    c.showPage()
    c.save()
    return buf.getvalue()


def render_poster(info: dict) -> Tuple[bytes, bytes, List[str]]:
    ops = poster_scene(info)
    problems = check_scene(ops)
    if problems:
        raise RenderError("海报排版检查未通过：" + "；".join(problems))
    imgs = _images(info)
    texts = [op[3] for op in ops if op[0] == "text"]
    return render_png(ops, imgs), render_pdf(ops, imgs, info["title_main"]), texts


# ---- one-page summary (report) ----------------------------------------------

def render_report_pdf(rep: dict) -> bytes:
    from reportlab.pdfgen import canvas
    _register_pdf_fonts()
    Wp, Hp = A4
    m = 40
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, pageCompression=1)
    ev, st = rep["event"], rep["stats"]
    c.setTitle(f"活动小结 · {ev['title']}")
    c.setAuthor(_org())

    def text(x, y, s, key="sans", size=10, col=INK, align="l"):
        miss = missing_glyphs(s, key)
        if miss:
            raise RenderError(f"小结缺字：{''.join(miss)}")
        c.setFillColor(col)
        c.setFont(key, size)
        (c.drawString if align == "l" else c.drawCentredString if align == "m" else c.drawRightString)(x, y, s)

    def para(x, y, s, width, key="sans", size=10, leading=15, max_lines=6, col=INK):
        lines = wrap(s, key, size * 4, width * 4, max_lines)  # measure at 4x for precision
        for ln in lines:
            text(x, y, ln, key, size, col)
            y -= leading
        return y

    c.setFillColor(PAPER)
    c.rect(0, 0, Wp, Hp, stroke=0, fill=1)
    c.setFillColor(TEAL)
    c.rect(0, Hp - 8, Wp, 8, stroke=0, fill=1)
    y = Hp - 56
    text(m, y + 14, f"{_org()} · 活动小结", "sans_bold", 10, TEAL)
    title = ev["title"]
    tsz = 22
    while tsz > 12 and text_width(title, "serif_black", tsz * 4) / 4 > Wp - 2 * m:
        tsz -= 1
    text(m, y - 14, title, "serif_black", tsz, INK)
    text(m, y - 34, f"{rep['when']} · {ev['location']}", "sans", 10, MUTED)
    text(Wp - m, y + 14, f"状态：{rep['status_label']}", "sans", 9, MUTED, "r")
    # stat boxes
    y = Hp - 150
    rate = st["attendance_rate"]
    rate_s = "—" if rate is None else f"{rate * 100:.0f}%"
    boxes = [("报名", f"{st['registered']} 人"), ("签到", f"{st['arrived']} 人"), ("未到", f"{st['absent']} 人"),
             ("到场率", rate_s), ("行前提醒送达", f"{st['reminders']['reminder']['delivered']} 人")]
    bw = (Wp - 2 * m - 4 * 8) / 5
    for i, (lab, val) in enumerate(boxes):
        x = m + i * (bw + 8)
        c.setFillColor("#FFFFFF")
        c.setStrokeColor("#E3D6C2")
        c.roundRect(x, y - 10, bw, 62, 8, stroke=1, fill=1)
        text(x + 10, y + 34, lab, "sans", 9, MUTED)
        text(x + 10, y + 4, val, "serif_black", 20, TEAL_DARK if lab != "未到" else ORANGE)
    if rate is None:
        text(m, y - 26, "暂无有效报名，到场率不计算（分母为 0）。", "sans", 9, ORANGE)
    y -= 46
    text(m, y, f"名额 {st['capacity']} · 余位 {st['remaining']} · 取消 {st['cancelled']} · 报名确认送达 "
               f"{st['reminders']['confirmation']['delivered']}/{st['reminders']['confirmation']['targets']} · 行前提醒送达 "
               f"{st['reminders']['reminder']['delivered']}/{st['reminders']['reminder']['targets']}", "sans", 9, MUTED)
    text(m, y - 13, "送达口径：本地收件器 / 短信沙箱回执，非真实手机或外部邮箱送达。", "sans", 8, MUTED)
    # sounds
    y -= 44
    text(m, y, "声音档案", "serif_black", 14, INK)
    text(Wp / 2 - 10, y, f"共 {st['sounds']['total']} 段", "sans", 10, MUTED, "r")
    y -= 22
    mx = max([b["count"] for b in st["sounds"]["by_category"]] or [1]) or 1
    for b in st["sounds"]["by_category"][:6]:
        text(m, y, b["category"], "sans", 10)
        text(m + 90, y, f"{b['count']} 段", "sans", 10)
        c.setFillColor("#E1EFE9")
        c.roundRect(m + 140, y - 2, Wp / 2 - m - 150, 9, 4, stroke=0, fill=1)
        c.setFillColor(TEAL)
        c.roundRect(m + 140, y - 2, (Wp / 2 - m - 150) * b["count"] / mx, 9, 4, stroke=0, fill=1)
        y -= 20
    if not st["sounds"]["by_category"]:
        text(m, y, "暂无归档声音。", "sans", 10, MUTED)
        y -= 20
    # review (right column)
    ry = Hp - 270
    rx = Wp / 2 + 10
    src = (rep.get("summary_source") or {}).get("label") or ""
    text(rx, ry, "现场回顾", "serif_black", 14, INK)
    rev_src = "组织者编辑" if rep.get("review_edited") else src
    if rev_src:
        text(Wp - m, ry, rev_src, "sans", 8, MUTED, align="r")
    ry = para(rx, ry - 20, rep["review_text"] or "（未填写）", Wp - m - rx, size=10, leading=15, max_lines=7)
    y = min(y, ry) - 16
    text(m, y, "下次调整", "serif_black", 14, INK)
    y -= 20
    for a in (rep["next_actions"] or [])[:5]:
        mark = "☑" if a.get("done") else "□"
        mark = "√ " if a.get("done") else "○ "
        y = para(m, y, f"{mark}{a['text']}" + (f"（{a['owner']}）" if a.get("owner") else ""), Wp - 2 * m, size=10, leading=15, max_lines=2)
    y -= 6
    text(m, y, f"改进建议（{src or '由签到、提醒与归档数据得出'}）", "serif_black", 12, INK)
    y -= 18
    for sgt in rep["suggestions"][:5]:
        y = para(m, y, f"· {sgt['text']}", Wp - 2 * m, size=9.5, leading=13, max_lines=2)
        y = para(m + 10, y, f"依据：{sgt['basis']}", Wp - 2 * m - 10, size=8, leading=11, max_lines=1, col=MUTED)
        if y < 70:
            break
    c.setStrokeColor("#E3D6C2")
    c.line(m, 52, Wp - m, 52)
    text(m, 38, "隐私：本小结只含汇总数据，不含任何姓名与联系方式；报名信息仅用于本次活动，按期删除。", "sans", 8, MUTED)
    text(m, 26, f"生成时间 {rep['generated_label']} · 数据来源：报名、签到、通知回执与声音归档记录", "sans", 8, MUTED)
    c.showPage()
    c.save()
    return buf.getvalue()


# ---- plan export ------------------------------------------------------------

def render_plan_pdf(ev_info: dict, plan: dict, revision_label: str) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    _register_pdf_fonts()
    allt = " ".join([ev_info["title"], revision_label, str(plan)])
    miss = missing_glyphs(allt, "sans")
    if miss:
        raise RenderError(f"方案缺字：{''.join(miss[:10])}")
    base = ParagraphStyle("b", fontName="sans", fontSize=9.5, leading=14, wordWrap="CJK", textColor=INK)
    h1 = ParagraphStyle("h1", parent=base, fontName="serif_black", fontSize=18, leading=24)
    h2 = ParagraphStyle("h2", parent=base, fontName="serif_black", fontSize=12.5, leading=18, spaceBefore=8, textColor=TEAL_DARK)
    small = ParagraphStyle("s", parent=base, fontSize=8, leading=11, textColor=MUTED)
    P = lambda s, st=base: Paragraph(str(s).replace("&", "&amp;").replace("<", "&lt;"), st)  # noqa: E731

    def table(rows, widths):
        t = Table([[P(c) for c in r] for r in rows], colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5F1E8")),
                               ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D8C7AE")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"策划案 · {ev_info['title']}", author=_org())
    fw = A4[0] - 32 * mm
    s = [P(ev_info["title"], h1), P(f"{ev_info['when']} · {ev_info['location']} · {ev_info['fee']} · 限 {ev_info['capacity']} 人", base),
         P(f"方案版本：{revision_label}", small), Spacer(1, 6), P(plan["summary"]), Spacer(1, 4)]
    s += [P("目标", h2)] + [P(f"· {o}") for o in plan.get("objectives", [])]
    g = plan["groups"]
    s += [P("分组与分工", h2), P(f"{g['count']} 组 × 每组 {g['size']} 人。{g['note']}")]
    s.append(table([["角色", "负责人", "职责"]] + [[r["role"], r["owner"], r["duty"]] for r in plan["roles"]], [fw * .25, fw * .15, fw * .6]))
    s += [P("执行节点", h2), table([["时间", "节点", "负责人", "说明"]] + [[t["time"], t["title"], t["owner"], t["detail"]] for t in plan["timeline"]],
                                   [fw * .1, fw * .18, fw * .12, fw * .6])]
    s += [P("准备事项", h2), table([["事项", "负责人", "截止", "状态"]] + [[p["title"], p["owner"], p["due"], "已完成" if p["done"] else "待办"] for p in plan["prep"]],
                                   [fw * .5, fw * .15, fw * .15, fw * .2])]
    s += [P("设备清单", h2), table([["设备", "数量", "负责人", "备注"]] + [[e["name"], f"{e['qty']} {e['unit']}", e["owner"], e["note"]] for e in plan["equipment"]],
                                   [fw * .25, fw * .15, fw * .15, fw * .45])]
    b = plan["budget"]
    s += [P("预算", h2), table([["项目", "数量", "单价", "小计", "备注"]] + [[i["name"], i["qty"], f"¥{i['unit_cents'] / 100:.2f}", f"¥{i['subtotal_cents'] / 100:.2f}", i["note"]] for i in b["items"]]
                               + [["合计", "", "", f"¥{b['total_cents'] / 100:.2f}", f"上限 ¥{b['limit_cents'] / 100:.2f}"]],
                               [fw * .2, fw * .1, fw * .15, fw * .15, fw * .4])]
    s += [P("雨天预案", h2)] + [P(f"· {r}") for r in plan["rain_plan"]]
    s += [P("安全预案", h2)] + [P(f"· {r}") for r in plan["safety_plan"]]
    s += [P("可执行性校验", h2)] + [P(f"{'✓' if ck['ok'] else '✗'} {ck['rule']}：{ck['detail']}".replace("✓", "通过").replace("✗", "未通过")) for ck in plan.get("checks", [])]
    s += [Spacer(1, 8), P("报名信息仅用于本次活动签到与通知；本方案不含任何报名者个人信息。", small)]
    doc.build(s)
    return buf.getvalue()
