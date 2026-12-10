# -*- coding: utf-8 -*-
"""'후크' 스타일 썸네일: 나라 이름·국기 없이 제목과 후크에 집중.

구성: 위 작은 채널 표시 / 가운데~아래 큰 제목 (1줄 흰색, 1줄 단어별 색(하늘·노랑·분홍), 2줄 흰색 — 띠는 기본 없음(thumb_opts.band로 켬)) / 제목 위 빨간 후크 태그(짧을 때만).
배경은 장면 이미지 중 가장 선명하고 색이 살아 있는 것을 자동 선택합니다 (소재에 thumb_scene=번호 가 있으면 그 장면).
"""
import re
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps, ImageStat
import textfix  # noqa: F401

import os
from layout import W, H, _font, _fit_font, _circle_avatar
from common import visual_dir
import thumb_pop as TP

YELLOW = (255, 226, 0)
WORD_PALETTE = [(86, 222, 255), (255, 214, 10), (255, 92, 214)]   # 배너와 같은 단어 순서 색: 하늘 → 노랑 → 분홍 (1줄에 기본 적용)
RED = (235, 20, 20)
BASE_DIR = Path(__file__).resolve().parent


def _score(path):
    """선명도(경계 세기) + 색감 - 너무 어둡거나 밝거나 단색인 이미지는 감점."""
    try:
        im = Image.open(path).convert("RGB")
    except Exception:
        return -1
    im.thumbnail((256, 256))
    g = im.convert("L")
    edges = ImageStat.Stat(g.filter(ImageFilter.FIND_EDGES)).mean[0]
    r, gg, b = im.split()
    rg, yb = ImageChops.difference(r, gg), ImageChops.difference(ImageChops.add(r, gg, 0.5), b)
    color = ImageStat.Stat(rg).mean[0] + ImageStat.Stat(yb).mean[0]
    lum = ImageStat.Stat(g).mean[0]
    contrast = ImageStat.Stat(g).stddev[0]
    s = edges * 1.0 + color * 0.35 + contrast * 0.5
    if lum < 40 or lum > 215:
        s *= 0.5
    if contrast < 18:
        s *= 0.4
    return s


def custom_image(item):
    """직접 올린 썸네일 배경 이미지 경로 (없거나 파일이 없으면 None)"""
    p = (item or {}).get("thumb_image")
    if p:
        pp = Path(p) if Path(p).is_absolute() else BASE_DIR / p
        if pp.exists():
            return pp
    return None


def pick_scene(idx, item):
    c = custom_image(item)
    if c is not None:
        return c
    folder = visual_dir(BASE_DIR, idx, item)
    files = sorted(folder.glob("scene_*.png"))
    want = item.get("thumb_scene")
    if want:
        p = folder / f"scene_{int(want):02d}.png"
        if p.exists():
            return p
    if not files:
        return None
    return max(files, key=_score)


def background(idx, item, fallback):
    p = pick_scene(idx, item)
    if p is not None:
        try:
            return ImageOps.fit(Image.open(p).convert("RGB"), (W, H), Image.LANCZOS, centering=(0.5, 0.42))
        except Exception:
            pass
    return fallback(idx, item)


# 핸드폰 쇼츠 목록은 2:3 비율로 위·아래를 약 8% 씩 잘라 보여 주고, 아래쪽에는 영상 제목이 겹쳐 뜸(약 14%), 왼쪽 위에는 '새 동영상' 배지.
# → 글자는 화면의 78% 높이 위쪽에 모아야 보인다.
TEXT_BOTTOM = 0.78
BLOCK_MAX = 620
PANEL_H = 0.60      # 사진이 온전히 보이는 위쪽 비율 (아래 32% 는 글자 자리)


def panel_background(idx, item, fallback, ph=PANEL_H):
    """위쪽 68%: 사진을 잘리지 않게 그대로 / 아래: 같은 사진을 크게 흐리고 어둡게 늘인 '글자 자리'.
    둘 사이는 부드럽게 이어 붙여 경계가 티 나지 않게 한다. (item['thumb_opts']['layout']=='center' 이면 예전 방식)"""
    p = pick_scene(idx, item)
    try:
        src = Image.open(p).convert("RGB") if p is not None else fallback(idx, item).convert("RGB")
    except Exception:
        src = fallback(idx, item).convert("RGB")
    mh = int(H * ph)
    main = ImageOps.fit(src, (W, mh), Image.LANCZOS, centering=(0.5, 0.40))
    base = ImageOps.fit(src, (W, H), Image.LANCZOS, centering=(0.5, 0.5)).filter(ImageFilter.GaussianBlur(46))
    base = ImageEnhance.Brightness(base).enhance(0.42)
    im = base.copy()
    fade = int(H * 0.10)                       # 사진 아래쪽 10% 는 서서히 글자 자리로 녹아듦
    mask = Image.new("L", (W, mh), 255)
    md = ImageDraw.Draw(mask)
    for y in range(fade):
        md.line([(0, mh - fade + y), (W, mh - fade + y)], fill=int(255 * (1 - (y + 1) / fade) ** 1.4))
    im.paste(main, (0, 0), mask)
    return im


def shade_panel(im):
    """위쪽 채널 표시 자리만 살짝 어둡게. 글자 자리는 이미 어두움."""
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    for y in range(int(H * 0.13)):
        d.line([(0, y), (W, y)], fill=(0, 0, 0, int(110 * (1 - y / (H * 0.13)))))
    for y in range(int(H * 0.60), H):       # 글자 자리 아래쪽을 조금 더 눌러 글자 대비 확보
        t = (y - H * 0.60) / (H * 0.40)
        d.line([(0, y), (W, y)], fill=(0, 0, 0, int(70 * t)))
    return Image.alpha_composite(im.convert("RGBA"), over)


def shade(im):
    """사진을 살리고 글자가 놓이는 가운데~아래만 어둡게 + 가장자리 비네팅."""
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    for y in range(H):
        t = y / (H - 1)
        a = int(110 * max(0, 1 - t / 0.13)) if t < 0.13 else 0
        if t > 0.45:
            a = int(215 * min(1.0, (t - 0.45) / 0.35))
        d.line([(0, y), (W, y)], fill=(0, 0, 0, a))
    return Image.alpha_composite(im.convert("RGBA"), over)


def hook_tag(item):
    """후크의 첫 문장을 짧게 (20자 이하일 때만 태그로 사용)."""
    h = str(item.get("hook") or "").strip()
    if not h:
        return ""
    first = re.split(r"(?<=[.!?])\s+", h)[0].strip().rstrip(".")
    lim = 22 if re.search(r"[가-힣]", first) else 40   # 영어는 글자 수가 더 많아도 한 줄에 들어감
    return first if 4 <= len(first) <= lim else ""


def _hex(c, default):
    try:
        c = str(c).lstrip("#")
        return tuple(int(c[k:k + 2], 16) for k in (0, 2, 4))
    except Exception:
        return default


def _words_width(d, words, font):
    sp = d.textlength(" ", font=font)
    return sum(d.textlength(w, font=font) for w in words) + sp * max(0, len(words) - 1), sp


def _word_fonts(text, font, sizes, fp):
    """단어별 글꼴. sizes = {단어 순번(문자열): 크기 배율}. 배율이 없으면 기본 글꼴."""
    out = []
    for k, w in enumerate(text.split()):
        sc = float((sizes or {}).get(str(k), 1.0) or 1.0)
        out.append((w, font if abs(sc - 1.0) < 1e-6 else _font(max(16, int(font.size * sc)), True, fp)))
    return out


def line_width(d, wf):
    sp = d.textlength(" ", font=wf[0][1]) if wf else 0
    return sum(d.textlength(w, font=f) for w, f in wf) + sp * max(0, len(wf) - 1), sp


def draw_words(d, text, font, cx, y, colors, default, stroke=0, stroke_fill=(0, 0, 0), sizes=None, fp=None):
    """단어별 색·크기로 가운데 정렬해 그림 (큰 단어도 글줄 아래쪽 기준선에 맞춤). colors/sizes = {단어 순번(문자열): 값}"""
    wf = _word_fonts(text, font, sizes, fp)
    tw, sp = line_width(d, wf)
    top = max((f.size for _, f in wf), default=font.size)
    x = cx - tw / 2
    for k, (w, f) in enumerate(wf):
        col = _hex(colors.get(str(k)), default) if colors.get(str(k)) else default
        d.text((x, y + (top - f.size) * 0.84), w, font=f, fill=col, stroke_width=stroke, stroke_fill=stroke_fill)
        x += d.textlength(w, font=f) + sp


def band_image(kind, w, h, color, seed, opacity=100, angle=-2.0):
    """2줄 뒤 띠. kind: brush(붓터치) / rect(사각) / round(둥근 알약) / skew(비스듬한 평행사변형)"""
    if kind == "brush":
        b = TP.brush(w, h, seed)
        a = b.getchannel("A")
        out = Image.new("RGBA", b.size, color + (255,))
        out.putalpha(a)
        out = out.rotate(angle + 2, resample=Image.BICUBIC, expand=True) if angle + 2 else out   # brush() 안에서 이미 -2° 회전
    else:
        pad = 40
        sc = 3                                                     # 가장자리를 매끈하게 3배로 그려 줄임
        im = Image.new("L", ((w + pad * 2) * sc, (h + pad * 2) * sc), 0)
        d = ImageDraw.Draw(im)
        x0, y0, x1, y1 = pad * sc, pad * sc, (pad + w) * sc, (pad + h) * sc
        if kind == "round":
            d.rounded_rectangle((x0, y0, x1, y1), radius=(y1 - y0) // 2, fill=255)
        elif kind == "skew":
            k = int(h * 0.28) * sc
            d.polygon([(x0 + k, y0), (x1 + k, y0), (x1 - k, y1), (x0 - k, y1)], fill=255)
        else:
            d.rectangle((x0, y0, x1, y1), fill=255)
        im = im.resize((w + pad * 2, h + pad * 2), Image.LANCZOS)
        out = Image.new("RGBA", im.size, color + (255,))
        out.putalpha(im)
        if angle:
            out = out.rotate(angle, resample=Image.BICUBIC, expand=True)
    if opacity < 100:
        out.putalpha(out.getchannel("A").point(lambda v: int(v * opacity / 100)))
    return out


def make(idx, item, channel, handle, avatar, fallback_background):
    """item['thumb_opts'] = {scale1, scale2 (글씨 크기 배율), angle (기울기°), dy (세로 이동 px),
    colors1, colors2 ({단어 순번: 색}), tag (후크 태그 on/off)}"""
    o = item.get("thumb_opts") or {}
    panel = (o.get("layout") or "panel") != "center"      # 기본: 사진 위 / 글자 아래 분리 (사진 속 주요 대상을 글자가 가리지 않게)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 255))      # 글자 크기를 정하는 동안 쓸 임시 판 (진짜 배경은 아래에서 글자 높이에 맞춰 만듦)
    d = ImageDraw.Draw(im)

    t1 = str(o.get("text1") or item.get("title_line1") or item.get("topic") or "").strip()    # 썸네일 전용 문구 (영상 제목과 따로)
    t2 = str(o.get("text2") if o.get("text2") is not None and str(o.get("text2")).strip() else (item.get("title_line2") or "")).strip()
    if item.get("rap"):      # 랩 버전 아랫줄: "랩으로 듣는 이야기" 앞에 'X랩', 'O랩', '?랩' 같은 말머리를 소재마다 (고정된 무작위로) 붙임 — 랩이 시원찮을 수도 있다는 병맛 암시
        _pre = ["", "X", "O", "?", "??", "ㅋ", "!?", ""]
        t2 = _pre[(idx * 2654435761 >> 7) % len(_pre)] + "랩으로 듣는 이야기"
    z1, z2 = o.get("sizes1") or {}, o.get("sizes2") or {}
    import fonts as _F
    # 글씨체 우선순위: 영상별 지정 > 기본 설정(랩은 FONT_THUMB_RAP, 일반은 FONT_THUMB) > 기본값(랩=구기 각진체, 일반=동해독도)
    if item.get("rap"):
        fp = _F.path(o.get("font")) or _F.path(os.environ.get("FONT_THUMB_RAP", "").strip()) or _F.path("gugi")
    else:
        fp = _F.path(o.get("font")) or _F.role_path("thumb") or _F.path("dokdo")
    s1, s2 = float(o.get("scale1", 1.0) or 1.0), float(o.get("scale2", 1.0) or 1.0)
    f1 = _font(max(20, int(_fit_font(d, t1, W - 60, 330, 80, font_path=fp).size * s1)), True, fp)
    f2 = _font(max(20, int(_fit_font(d, t2, W - 110, 300, 76, font_path=fp).size * s2)), True, fp) if t2 else None
    gap = 26
    _tmp = ImageDraw.Draw(Image.new("RGB", (4, 4)))
    while f1.size > 30 and line_width(_tmp, _word_fonts(t1, f1, z1, fp))[0] > W - 50:    # 큰 단어가 들어가 화면을 넘으면 줄 전체를 줄임
        f1 = _font(int(f1.size * 0.95), True, fp)
    while f2 and f2.size > 30 and line_width(_tmp, _word_fonts(t2, f2, z2, fp))[0] > W - 100:
        f2 = _font(int(f2.size * 0.95), True, fp)
    _m1 = max([f1.size] + [int(f1.size * float(v or 1)) for v in z1.values()])
    _m2 = max([f2.size] + [int(f2.size * float(v or 1)) for v in z2.values()]) if f2 else 0
    h1 = int(_m1 * 1.18)
    h2 = int(_m2 * 1.5) if f2 else 0
    tag = (str(o.get("tag_text") or "").strip() or hook_tag(item)) if o.get("tag", False) else ""
    tag_bg = _hex(o.get("tag_color"), RED) if o.get("tag_color") else RED
    tag_fg = _hex(o.get("tag_fg"), (255, 255, 255)) if o.get("tag_fg") else (255, 255, 255)
    tag_h = 100 if tag else 0
    block = tag_h + (30 if tag else 0) + h1 + (gap + h2 if f2 else 0)
    while panel and block > BLOCK_MAX and f1.size > 60:      # 안전 영역(핸드폰에서 잘리지 않는 곳)에 못 들어가면 글자를 조금 줄임
        f1 = _font(int(f1.size * 0.95), True, fp)
        f2 = _font(int(f2.size * 0.95), True, fp) if f2 else None
        _m1 = max([f1.size] + [int(f1.size * float(v or 1)) for v in z1.values()])
        _m2 = max([f2.size] + [int(f2.size * float(v or 1)) for v in z2.values()]) if f2 else 0
        h1 = int(_m1 * 1.18)
        h2 = int(_m2 * 1.5) if f2 else 0
        block = tag_h + (30 if tag else 0) + h1 + (gap + h2 if f2 else 0)
    ph = PANEL_H
    if panel:
        y0 = int(H * TEXT_BOTTOM) - block + int(o.get("dy", 0))   # 글자 덩어리의 아래쪽 끝을 '안전 영역' 아래 끝에 맞춤
        ph = min(PANEL_H, max(0.40, (y0 + 40) / H))             # 글자가 크면 사진 영역을 줄여 글자 자리를 넓힘 (글자는 줄이지 않음)
        y0 = max(y0, int(H * ph) - 40)
        im = shade_panel(panel_background(idx, item, fallback_background, ph))
        d = ImageDraw.Draw(im)
    else:
        y0 = int(H * 0.60) - block // 2 + 120 + int(o.get("dy", 0))
        im = shade(background(idx, item, fallback_background))
        d = ImageDraw.Draw(im)
    av = _circle_avatar(96, avatar if Path(avatar).exists() else None, channel[:1])      # 상단 채널 표시 (작게)
    im.alpha_composite(av, (46, 54))
    d.text((165, 62), channel, font=_font(42), fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
    d.text((165, 114), handle, font=_font(32, bold=False), fill=(230, 230, 230), stroke_width=3, stroke_fill=(0, 0, 0))

    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))     # 글자 덩어리를 따로 그려 한꺼번에 기울임
    ld = ImageDraw.Draw(lay)
    y = y0
    if tag:
        ft = _fit_font(ld, tag, W - 260, 56, 34)
        tw = ld.textlength(tag, font=ft)
        x0 = (W - tw) / 2 - 36
        ld.rounded_rectangle((x0, y, x0 + tw + 72, y + tag_h), radius=tag_h // 2, fill=tag_bg, outline=_hex(o.get("tag_line"), (255, 255, 255)) if o.get("tag_line") else (255, 255, 255), width=5)
        ld.text(((W - tw) / 2, y + (tag_h - ft.size) / 2 - 4), tag, font=ft, fill=tag_fg)
        y += tag_h + 30

    c1 = o.get("colors1") or ({str(k): "%02x%02x%02x" % WORD_PALETTE[k % len(WORD_PALETTE)] for k in range(len(t1.split()))} if o.get("auto_colors", True) else {})
    draw_words(ld, t1, f1, W // 2, y, c1, _hex(o.get("color1"), (255, 255, 255)) if o.get("color1") else (255, 255, 255), stroke=13, sizes=z1, fp=fp)
    y += h1 + gap
    if f2:
        w2 = line_width(ld, _word_fonts(t2, f2, z2, fp))[0]
        kind = o.get("band", "none")   # 기본은 띠 없음
        if kind != "none":
            bw = max(60, int(w2) + int(o.get("band_w", 90)))
            bh = max(30, int(f2.size * 1.25 * float(o.get("band_h", 1.0))))
            bs = band_image(kind, bw, bh, _hex(o.get("band_color"), YELLOW) if o.get("band_color") else YELLOW,
                            idx * 11 + len(t2), int(o.get("band_opacity", 100)), float(o.get("band_angle", -2.0)))
            cy = y + 0.625 * f2.size + 18 + int(o.get("band_dy", 0))     # 띠 중심 (높이·기울기를 바꿔도 글자 중심은 그대로)
            lay.alpha_composite(bs, (int((W - bs.width) / 2), int(cy - bs.height / 2)))
        ld = ImageDraw.Draw(lay)
        draw_words(ld, t2, f2, W // 2, y + (f2.size * 1.25 - f2.size) / 2 - 18, o.get("colors2") or {},
                   _hex(o.get("color2"), (0, 0, 0)) if o.get("color2") else ((255, 255, 255) if kind == "none" else (0, 0, 0)),
                   stroke=13 if kind == "none" else 0, sizes=z2, fp=fp)      # 띠가 없으면 1줄처럼 검정 외곽선으로 글자를 살린다
    ang = float(o.get("angle", 0) or 0)
    if ang:
        lay = lay.rotate(ang, resample=Image.BICUBIC, center=(W // 2, y0 + block // 2))
    im.alpha_composite(lay)
    return im.convert("RGB")
