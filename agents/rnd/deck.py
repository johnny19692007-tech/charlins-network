"""Monday presentation deck for the R&D findings (PowerPoint, opens in Keynote / Google Slides too)."""
import io
from urllib.parse import urlparse

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

from network import config

BLACK, YELLOW, GREEN, RED, WHITE, GREY = (RGBColor(0x11, 0x11, 0x11), RGBColor(0xF7, 0xC6, 0x00),
                                          RGBColor(0x0E, 0x8A, 0x3A), RGBColor(0xD7, 0x26, 0x1E),
                                          RGBColor(0xFF, 0xFF, 0xFF), RGBColor(0xB5, 0xB5, 0xB5))
HEAD, BODY = "Arial Black", "Arial"
W, H = Inches(13.333), Inches(7.5)
M = Inches(0.6)


def _clip(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _bg(slide, color=BLACK):
    f = slide.background.fill
    f.solid()
    f.fore_color.rgb = color


def _text(slide, x, y, w, h, runs, size=20, color=WHITE, font=BODY, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
          spacing=6):
    """runs: list of paragraphs; each paragraph is a str or a list of (text, {bold,color,size}) parts."""
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = 0
    for i, para in enumerate(runs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(spacing)
        for part, style in ([(para, {})] if isinstance(para, str) else para):
            r = p.add_run()
            r.text = part
            r.font.name = style.get("font", font)
            r.font.size = Pt(style.get("size", size))
            r.font.bold = style.get("bold", False)
            r.font.color.rgb = style.get("color", color)
    return tb


def _bar(slide, color=YELLOW):
    s = slide.shapes.add_shape(1, 0, 0, W, Inches(0.12))
    s.fill.solid()
    s.fill.fore_color.rgb = color
    s.line.fill.background()


def _logo(slide, size=Inches(0.9), x=None, y=Inches(0.35)):
    logo = config.ROOT / "assets" / "logo.png"
    if logo.exists():
        slide.shapes.add_picture(str(logo), x if x is not None else W - M - size, y, height=size)


def _slide(prs, title, kicker=None, bar=YELLOW):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _bg(s)
    _bar(s, bar)
    _logo(s, Inches(0.75))
    if kicker:
        _text(s, M, Inches(0.38), Inches(10), Inches(0.4), [kicker.upper()], size=13, color=GREY, font=BODY)
    _text(s, M, Inches(0.7), Inches(11), Inches(0.9), [title], size=34, color=YELLOW, font=HEAD)
    return s


def _bullets(items, size=19, n=6, length=120, marker="■ ", marker_color=YELLOW):
    return [[(marker, {"color": marker_color, "size": size - 6}), *item] if isinstance(item, list)
            else [(marker, {"color": marker_color, "size": size - 6}), (_clip(item, length), {})]
            for item in items[:n]]


def _design_image(history):
    """The design John loved most recently (if its print file can be fetched)."""
    import json
    from network.memory import Memory
    import requests
    m = Memory("studio").data
    loved = [p["no"] for p in m["pitches"] if p.get("status") == "paid"]
    loved += [f.get("pitch_no") for f in m["feedback"] if f.get("verdict") in ("love", "approved") and f.get("pitch_no")]
    for no in reversed(loved):
        p = next((x for x in m["pitches"] if x["no"] == no), None)
        url = ((p or {}).get("production") or {}).get("print_file")
        if not url:
            continue
        try:
            r = requests.get(url, timeout=20)
            if r.ok and r.content[:4] == b"\x89PNG":
                return p, r.content
        except Exception:
            continue
    return None, None


def build(d, history=None):
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    sd = d.get("studio_direction") or {}

    # 1. title
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _bg(s)
    _bar(s, YELLOW)
    _logo(s, Inches(2.6), x=W - M - Inches(2.6), y=Inches(2.2))
    _text(s, M, Inches(1.1), Inches(9), Inches(0.5), [f"CHARLIN'S R&D · WEEK OF {d.get('week_of', '')}"],
          size=16, color=GREY)
    _text(s, M, Inches(1.8), Inches(8.6), Inches(3.4), [_clip(d.get("headline"), 140)], size=40, color=YELLOW,
          font=HEAD, anchor=MSO_ANCHOR.TOP)
    _text(s, M, Inches(5.4), Inches(8.4), Inches(1.6), [_clip(d.get("season"), 260)], size=18, color=WHITE)

    # 2. the week ahead
    s = _slide(prs, "The weeks ahead", "Season & calendar")
    _text(s, M, Inches(1.8), Inches(12), Inches(5.3), _bullets(
        [[(f"{_clip(c.get('date'), 16)}  ", {"bold": True, "color": YELLOW}), (_clip(c.get("event"), 60), {"bold": True}),
          (f"  {_clip(c.get('why'), 95)}", {"color": GREY, "size": 16})] for c in d.get("calendar", [])], n=6), size=21,
        spacing=12)

    # 3. trends
    s = _slide(prs, "What's trending", "Research", bar=GREEN)
    paras = []
    for t in d.get("trends", [])[:5]:
        host = urlparse(t.get("source", "")).netloc.replace("www.", "")
        paras.append([("■ ", {"color": GREEN, "size": 14}), (_clip(t.get("trend"), 70), {"bold": True}),
                      (f"  → {_clip(t.get('implication'), 110)}", {}), (f"  ({host})" if host else "", {"color": GREY, "size": 12})])
    _text(s, M, Inches(1.8), Inches(12), Inches(5.3), paras, size=19, spacing=12)

    # 4. what worked for us
    s = _slide(prs, "What worked for us", "Our results", bar=RED)
    r = d.get("our_results") or {}
    pitch, img = _design_image(history)
    col = Inches(4.1) if img else Inches(5.8)
    _text(s, M, Inches(1.8), col, Inches(0.5), ["WORKED"], size=16, color=GREEN, font=HEAD)
    _text(s, M, Inches(2.3), col, Inches(4.6), _bullets(r.get("worked", []), size=17, n=4, length=100, marker_color=GREEN),
          size=17)
    x2 = M + col + Inches(0.4)
    _text(s, x2, Inches(1.8), col, Inches(0.5), ["DIDN'T"], size=16, color=RED, font=HEAD)
    _text(s, x2, Inches(2.3), col, Inches(4.6), _bullets(r.get("didnt", []), size=17, n=4, length=100, marker_color=RED),
          size=17)
    if img:
        from PIL import Image
        im = Image.open(io.BytesIO(img)).convert("RGBA")
        im = im.crop(im.getbbox() or (0, 0, *im.size))
        im.thumbnail((900, 900))
        buf = io.BytesIO()
        im.save(buf, "PNG")
        card, pad = Inches(3.2), Inches(0.2)
        cx, cy = W - M - card, Inches(1.8)
        bg = s.shapes.add_shape(5, cx, cy, card, card)  # rounded rectangle, light card so dark art shows
        bg.fill.solid()
        bg.fill.fore_color.rgb = WHITE
        bg.line.fill.background()
        side = card - 2 * pad
        ratio = im.width / im.height
        pw, ph = (side, int(side / ratio)) if ratio >= 1 else (int(side * ratio), side)
        s.shapes.add_picture(io.BytesIO(buf.getvalue()), cx + pad + (side - Emu(pw)) // 2, cy + pad + (side - Emu(ph)) // 2,
                             width=Emu(pw), height=Emu(ph))
        _text(s, cx, cy + card + Inches(0.12), card, Inches(0.6),
              [f"John's pick: #{pitch['no']} {_clip(pitch['title'], 38)}"], size=12, color=GREY, align=PP_ALIGN.CENTER)

    # 5. studio direction
    s = _slide(prs, "This week the Studio makes…", "Direction for the design team")
    _text(s, M, Inches(1.65), Inches(12), Inches(0.6), [_clip(" · ".join(sd.get("themes", [])), 110)], size=17,
          color=GREY)
    _text(s, M, Inches(2.25), Inches(7.4), Inches(4.8), _bullets(
        [[(f"{_clip(m.get('product'), 24)}: ", {"bold": True, "color": YELLOW}), (_clip(m.get("idea"), 100), {}),
          (f"  ({_clip(m.get('when'), 24)})", {"color": GREY, "size": 14})] for m in sd.get("make", [])], n=5), size=18,
        spacing=10)
    x2 = M + Inches(7.8)
    _text(s, x2, Inches(2.25), Inches(4.3), Inches(0.4), ["DO"], size=14, color=GREEN, font=HEAD)
    _text(s, x2, Inches(2.65), Inches(4.3), Inches(2.0), _bullets(sd.get("do", []), size=15, n=3, length=80,
                                                                 marker_color=GREEN), size=15, spacing=4)
    _text(s, x2, Inches(4.6), Inches(4.3), Inches(0.4), ["DON'T"], size=14, color=RED, font=HEAD)
    _text(s, x2, Inches(5.0), Inches(4.3), Inches(2.0), _bullets(sd.get("dont", []), size=15, n=3, length=80,
                                                                marker_color=RED), size=15, spacing=4)

    # 6. marketing
    s = _slide(prs, "Marketing moves", "Cheap, doable this week", bar=GREEN)
    _text(s, M, Inches(1.8), Inches(12), Inches(5.3), _bullets(
        [[(_clip(m.get("idea"), 100), {"bold": True}),
          (f"  {_clip(m.get('channel'), 30)} · {_clip(m.get('when'), 30)} · {m.get('effort', '')} effort",
           {"color": GREY, "size": 15})] for m in d.get("marketing", [])], n=5, marker_color=GREEN), size=20, spacing=14)

    # 7. experiments + sources
    s = _slide(prs, "Try this week", "Experiments", bar=RED)
    _text(s, M, Inches(1.8), Inches(12), Inches(2.8), _bullets(d.get("experiments", []), size=20, n=3, length=130,
                                                              marker_color=RED), size=20, spacing=12)
    srcs = [urlparse(u).netloc.replace("www.", "") for u in d.get("sources", []) if str(u).startswith("http")]
    srcs = list(dict.fromkeys(srcs))[:14]
    if srcs:
        _text(s, M, Inches(5.6), Inches(12), Inches(1.4), ["Sources: " + " · ".join(srcs)], size=11, color=GREY)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
