"""롱폼 챕터용 '대사에 맞춘 작은 시각 자료' 모음 (모두 우상단·반투명이라 뒤 배경이 보임)
 - inset      : 핵심 인물/물건 사진 + 이름 (위키피디아 대표 사진)
 - locmap     : 소재 위치 지도 (map_scene)
 - versus     : 분쟁 - 왼쪽 주장 / 오른쪽 주장 / 가운데 권투 글러브가 부딪히는 애니메이션
 - split      : 협상 - 가운데가 갈라지는 애니메이션 (섬/문서가 둘로 나뉨)
rec["visuals"] = [{"type": "inset"|"locmap"|"versus"|"split", "sentence": n, "dur": 초, ...}]
각 함수는 [(시작 후 경과초, RGBA 레이어)] 목록을 돌려준다. 마지막 조각은 dur 까지 유지된다."""
import io
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw

W, H = 1920, 1080
HERE = Path(__file__).parent
ASSET = HERE / "lf_assets"
RED, BLUE, GOLD = (214, 62, 62), (52, 108, 214), (255, 214, 64)


def _R():
    import longform_render as R
    return R


def _layer():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def _rr(layer, box, r, fill):
    ImageDraw.Draw(layer).rounded_rectangle(box, r, fill=fill)


def _fade(layer, k):
    if k >= 0.999:
        return layer
    a = layer.getchannel("A").point(lambda v: int(v * k))
    out = layer.copy()
    out.putalpha(a)
    return out


# ------------------------------------------------------------------ 위키 사진
def wiki_thumb(title, lang="en", width=640):
    """위키피디아 문서 대표 사진을 받아 캐시. 실패하면 None (그 자료는 건너뜀)"""
    ASSET.mkdir(exist_ok=True)
    dest = ASSET / (f"{lang}_" + "".join(c if c.isalnum() else "_" for c in title) + ".jpg")
    if dest.exists() and dest.stat().st_size > 2000:
        return dest
    try:
        import requests
        s = requests.get(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}",
                         headers={"User-Agent": "gonmau-shorts/1.0"}, timeout=20).json()
        src = (s.get("thumbnail") or {}).get("source") or (s.get("originalimage") or {}).get("source")
        if not src:
            return None
        r = requests.get(src, headers={"User-Agent": "gonmau-shorts/1.0"}, timeout=30)
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
        im.thumbnail((width * 2, width * 2))
        im.save(dest, quality=90)
        return dest
    except Exception as e:
        print(f"    [사진 못 받음] {title}: {type(e).__name__}: {e}", flush=True)
        return None


# ------------------------------------------------------------------ 인물/물건 사진
def inset(img, caption, w=560):
    R = _R()
    im = img.convert("RGB")
    h = int(w * 0.72)
    sc = max(w / im.width, h / im.height)
    im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))))
    l, t = (im.width - w) // 2, max(0, (im.height - h) // 4)
    thumb = im.crop((l, t, l + w, t + h)).convert("RGBA")
    x0, y0 = W - 60 - w, 150
    lay = _layer()
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), 26, fill=255)
    lay.paste(thumb, (x0, y0), m)
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle((x0, y0, x0 + w, y0 + h), 26, outline=GOLD + (255,), width=5)
    if caption:
        f, ls = R.fit_lines(d, caption, w - 30, 46, 28, 1)
        bw = int(d.textlength(ls[0], font=f)) + 44
        bh = f.getmetrics()[0] + f.getmetrics()[1] + 18
        _rr(lay, (x0 + w - bw, y0 + h + 10, x0 + w, y0 + h + 10 + bh), 18, (10, 10, 16, 190))
        d = ImageDraw.Draw(lay)
        d.text((x0 + w - bw + 22, y0 + h + 19), ls[0], font=f, fill="white", stroke_width=2, stroke_fill=(0, 0, 0))
    return [(0.0, _fade(lay, 0.45)), (0.12, _fade(lay, 0.8)), (0.24, _fade(lay, 0.9))]


def locmap(item, idx, caption, w=560):
    import map_scene as MS
    tmp = ASSET / f"loc_{idx}.png"
    ASSET.mkdir(exist_ok=True)
    if not tmp.exists():
        if not MS.make_map(item, str(tmp), idx):
            return None
    return inset(Image.open(tmp), caption, w)


# ------------------------------------------------------------------ 글러브 / 패널
def _glove(d, cx, cy, s, col, flip=1):
    """간단한 권투 글러브 (flip=1: 오른쪽을 향함)"""
    d.rounded_rectangle((cx - 70 * s * flip if flip < 0 else cx - 100 * s, cy - 40 * s, cx + 100 * s if flip > 0 else cx + 70 * s, cy + 40 * s), int(30 * s), fill=col + (255,))
    fx = cx + 62 * s * flip
    d.ellipse((fx - 62 * s, cy - 56 * s, fx + 62 * s, cy + 56 * s), fill=col + (255,), outline=(255, 255, 255, 255), width=4)
    d.ellipse((cx + 10 * s * flip - 34 * s, cy - 78 * s, cx + 10 * s * flip + 34 * s, cy - 28 * s), fill=col + (255,), outline=(255, 255, 255, 255), width=3)
    cu = (cx - 120 * s * flip, cy - 38 * s, cx - 60 * s * flip, cy + 38 * s)
    d.rectangle((min(cu[0], cu[2]), cu[1], max(cu[0], cu[2]), cu[3]), fill=(245, 245, 250, 255))


def _panel(lay, x0, y0, x1, y1, col, who, claim, when, txtcol="white"):
    R = _R()
    _rr(lay, (x0, y0, x1, y1), 30, (10, 10, 18, 185))
    d = ImageDraw.Draw(lay)
    _rr(lay, (x0, y0, x1, y0 + 78), 30, col + (235,))
    d = ImageDraw.Draw(lay)
    d.rectangle((x0, y0 + 40, x1, y0 + 78), fill=col + (235,))
    f, ls = R.fit_lines(d, who, x1 - x0 - 40, 52, 30, 1)
    d.text(((x0 + x1) // 2, y0 + 40), ls[0], font=f, fill="white", anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0))
    f2, l2 = R.fit_lines(d, claim, x1 - x0 - 50, 44, 26, 3, bold=True)
    asc, desc = f2.getmetrics()
    yy = y0 + 100
    for x in l2:
        d.text(((x0 + x1) // 2, yy), x, font=f2, fill="white", anchor="mt", stroke_width=2, stroke_fill=(0, 0, 0))
        yy += asc + desc
    if when:
        f3, l3 = R.fit_lines(d, when, x1 - x0 - 40, 34, 22, 1, bold=False)
        d.text(((x0 + x1) // 2, y1 - 22), l3[0], font=f3, fill=GOLD + (255,), anchor="mb")


def versus(left, right, fps=12):
    """left/right = {"who": 나라/주체, "claim": 무엇을 주장했나, "when": 언제}. 패널이 양쪽에서 들어오고 글러브가 가운데서 부딪힌 뒤 VS"""
    top, bot = 150, 470
    L0, L1, R0, R1 = 90, 760, 1160, 1830        # 최종 패널 위치
    frames = []
    n_in = 7
    for i in range(n_in):                       # 1) 패널 입장 + 글러브 접근
        k = (i + 1) / n_in
        e = 1 - (1 - k) ** 3
        dx = int((1 - e) * 700)
        lay = _layer()
        _panel(lay, L0 - dx, top, L1 - dx, bot, RED, left["who"], left["claim"], left.get("when"))
        _panel(lay, R0 + dx, top, R1 + dx, bot, BLUE, right["who"], right["claim"], right.get("when"))
        d = ImageDraw.Draw(lay)
        gx = int(40 + (1 - e) * 130)
        _glove(d, W // 2 - 60 - gx + 40, (top + bot) // 2, 0.9, RED, 1)
        _glove(d, W // 2 + 60 + gx - 40, (top + bot) // 2, 0.9, BLUE, -1)
        frames.append((i / fps, _fade(lay, 0.82)))
    t0 = n_in / fps
    for j, sc in enumerate((1.9, 1.5, 1.2, 1.0)):   # 2) 충돌 → VS 확대 복귀
        lay = _layer()
        sh = (-8, 8, -4, 0)[j]
        _panel(lay, L0 + sh, top, L1 + sh, bot, RED, left["who"], left["claim"], left.get("when"))
        _panel(lay, R0 - sh, top, R1 - sh, bot, BLUE, right["who"], right["claim"], right.get("when"))
        d = ImageDraw.Draw(lay)
        cx, cy = W // 2, (top + bot) // 2
        if j < 2:
            for a in range(0, 360, 30):          # 충돌 불꽃
                r0, r1 = 40, 110 * (1.3 if j == 0 else 1.0)
                d.line((cx + math.cos(math.radians(a)) * r0, cy + math.sin(math.radians(a)) * r0,
                        cx + math.cos(math.radians(a)) * r1, cy + math.sin(math.radians(a)) * r1), fill=GOLD + (255,), width=8)
        R = _R()
        d.text((cx, cy), "VS", font=R.font(int(92 * sc)), fill=GOLD + (255,), anchor="mm", stroke_width=6, stroke_fill=(0, 0, 0))
        frames.append((t0 + j / fps, _fade(lay, 0.82)))
    return frames


def split(title, left, right, shape="island", fps=12):
    """협상/분할: 가운데 물체(섬 또는 문서)에 선이 위에서 아래로 그어지고 둘로 갈라진다.
    left/right = {"who": 이름, "note": 짧은 설명}"""
    R = _R()
    cx, cy = W - 60 - 430, 150 + 220          # 우상단 카드 중심
    cw, ch = 860, 440
    frames = []

    def base(split_k, line_k, gap):
        lay = _layer()
        _rr(lay, (cx - cw // 2, cy - ch // 2, cx + cw // 2, cy + ch // 2), 34, (10, 10, 18, 170))
        d = ImageDraw.Draw(lay)
        f, ls = R.fit_lines(d, title, cw - 60, 46, 28, 1)
        d.text((cx, cy - ch // 2 + 38), ls[0], font=f, fill="white", anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0))
        ox, oy = cx, cy + 20
        ow, oh = 420, 230
        if shape == "island":
            pts = [(-210, 10), (-170, -70), (-90, -110), (10, -100), (90, -115), (170, -60), (210, 20), (150, 100), (50, 120), (-60, 105), (-150, 85)]
        else:
            pts = [(-190, -110), (190, -110), (190, 110), (-190, 110)]
        def poly(side):
            ptsx = [(ox + x + (-gap if side < 0 else gap), oy + y) for x, y in pts]
            m = Image.new("L", (W, H), 0)
            ImageDraw.Draw(m).polygon(ptsx, fill=255)
            half = Image.new("L", (W, H), 0)
            ImageDraw.Draw(half).rectangle(((0 if side < 0 else ox + (-gap if side < 0 else gap)), 0, (ox - gap if side < 0 else W), H), fill=255)
            from PIL import ImageChops
            return ImageChops.multiply(m, half)
        if split_k:
            for side, col in ((-1, RED), (1, BLUE)):
                mm = poly(side)
                lay.paste(Image.new("RGBA", (W, H), col + (235,)), (0, 0), mm)
            d = ImageDraw.Draw(lay)
            for side, info in ((-1, left), (1, right)):
                tx = ox + side * 330 if False else ox + side * 150
                f2, l2 = R.fit_lines(d, info["who"], 300, 44, 26, 1)
                d.text((tx, oy - 6), l2[0], font=f2, fill="white", anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0))
                if info.get("note"):
                    f3, l3 = R.fit_lines(d, info["note"], 300, 30, 20, 1, bold=False)
                    d.text((tx, oy + 36), l3[0], font=f3, fill=(255, 255, 255, 240), anchor="mm", stroke_width=2, stroke_fill=(0, 0, 0))
        else:
            ptsx = [(ox + x, oy + y) for x, y in pts]
            d.polygon(ptsx, fill=(120, 150, 110, 235) if shape == "island" else (240, 236, 220, 235), outline=(255, 255, 255, 255))
            if line_k > 0:
                d.line((ox, oy - 130, ox, oy - 130 + int(260 * line_k)), fill=GOLD + (255,), width=8)
        return lay

    n = 6
    for i in range(n):                       # 1) 선 긋기
        frames.append((i / fps, _fade(base(False, (i + 1) / n, 0), 0.88)))
    t0 = n / fps
    for j, g in enumerate((2, 8, 16, 22, 26)):   # 2) 벌어짐
        frames.append((t0 + j / fps, _fade(base(True, 1, g), 0.88)))
    return frames
