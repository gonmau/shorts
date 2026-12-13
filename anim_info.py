# -*- coding: utf-8 -*-
"""움직이는 인포그래픽 장면 (숫자 카운트업 · 타임라인 · 지도 이동선).

소재의 "anim" 목록에 저장. 정한 문장 구간(s~e) 동안 이미지 영역(1000x1000)을 AI 이미지 대신 이 그래픽으로 채운다.
  {"kind": "counter",  "s": 3, "e": 4, "title": "", "rows": [{"label": "", "value": 1300, "unit": "미터", "text": ""}]}
  {"kind": "timeline", "s": 2, "e": 6, "title": "", "events": [{"when": "1977", "text": "발사"}, ...]}
  {"kind": "route",    "s": 5, "e": 6, "title": "", "points": [{"name": "그레이트슬레이브호", "lat": 61.5, "lon": -114}, ...],
                       "label": "약 600km", "pad": 0.35}
규칙(환각 방지): 화면에 쓰는 숫자는 대본에 실제로 나온 것만. 맞지 않으면 그 장면은 넣지 않는다(검증은 verify).
지도: Natural Earth(퍼블릭 도메인) 50m 국가 경계 — assets/natural_earth_50m.geojson"""
import json
import math
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parent
S = 1000
BG = (12, 16, 30)
LAND = (58, 74, 112)
LAND_EDGE = (110, 128, 172)
SEA = (10, 16, 32)
YEL = (255, 214, 0)
SKY = (56, 189, 248)
WHITE = (255, 255, 255)
SOFT = (196, 204, 226)
RED = (255, 88, 88)


def _font(size, bold=True):
    import overlays as O
    return O._font(size, bold)


def _ease(p):
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 3


def _text_c(d, xy, text, font, fill, anchor="mm", stroke=0):
    try:
        import textfix
        text = textfix.fix_for(font, str(text))
    except Exception:
        text = str(text).replace("\u00b7", ",")
    d.text(xy, text, font=font, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=(0, 0, 0))


def _fit(text, size, maxw, bold=True):
    f = _font(size, bold)
    while size > 28 and f.getlength(text) > maxw:
        size -= 4
        f = _font(size, bold)
    return f


def _alpha_mix(fg, bg, a):
    return tuple(int(bg[i] + (fg[i] - bg[i]) * a) for i in range(3))


def _title(d, title):
    if title:
        _text_c(d, (S // 2, 78), title, _fit(title, 64, S - 80), YEL, stroke=3)


# ------------------------------------------------------------------ 숫자
def _fmt(v, dec):
    return f"{v:,.{dec}f}" if dec else f"{int(round(v)):,}"


def frame_counter(spec, p):
    im = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(im)
    _title(d, spec.get("title"))
    rows = (spec.get("rows") or [])[:3]
    n = max(len(rows), 1)
    top, bot = 170, S - 60
    band = (bot - top) / n
    for k, r in enumerate(rows):
        a = _ease((p - k * 0.12) / 0.7)            # 위 행부터 차례로 올라간다
        cy = top + band * (k + 0.5)
        v = float(r.get("value") or 0)
        dec = int(r.get("dec") or 0)
        txt = _fmt(v * a, dec)
        big = _fit(txt, 220 if n == 1 else 170, S - 220)
        _text_c(d, (S // 2, cy - (10 if n == 1 else 6)), txt, big, WHITE, stroke=4)
        unit = str(r.get("unit") or "")
        lab = str(r.get("label") or "")
        sub = (lab + " · " + unit) if (lab and unit) else (lab or unit)
        if sub:
            _text_c(d, (S // 2, cy + (big.size * 0.78)), sub, _fit(sub, 56, S - 100), SKY, stroke=2)
        # 진행 막대
        bw = S - 240
        y = cy + band * 0.42 if n > 1 else cy + big.size * 0.78 + 70
        d.rounded_rectangle((120, y, 120 + bw, y + 12), 6, fill=(40, 50, 84))
        d.rounded_rectangle((120, y, 120 + max(bw * a, 12), y + 12), 6, fill=YEL)
    return im


# ------------------------------------------------------------------ 타임라인
def frame_timeline(spec, p):
    im = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(im)
    _title(d, spec.get("title"))
    ev = (spec.get("events") or [])[:6]
    n = max(len(ev), 1)
    top, bot = 200, S - 130
    x = 190
    gap = (bot - top) / max(n - 1, 1) if n > 1 else 0
    # 세로 줄: 진행도만큼 자란다
    d.line((x, top, x, bot), fill=(48, 58, 92), width=8)
    reach = top + (bot - top) * min(p * 1.08, 1.0)
    d.line((x, top, x, reach), fill=SKY, width=8)
    for k, e in enumerate(ev):
        y = top + gap * k
        a = _ease((p * 1.08 * (n - 1) - k + 0.6) / 0.6) if n > 1 else _ease(p / 0.4)
        if a <= 0:
            continue
        r = int(20 * a)
        d.ellipse((x - r, y - r, x + r, y + r), fill=YEL, outline=WHITE, width=4)
        col = _alpha_mix(YEL, BG, a)
        _text_c(d, (x + 50, y - 30), str(e.get("when") or ""), _fit(str(e.get("when") or ""), 74, 700), col, anchor="lm", stroke=2)
        t = str(e.get("text") or "")
        _text_c(d, (x + 50 + int(30 * (1 - a)), y + 42), t, _fit(t, 54, S - x - 100, bold=False), _alpha_mix(WHITE, BG, a), anchor="lm", stroke=2)
    return im


# ------------------------------------------------------------------ 지도
@lru_cache(maxsize=1)
def _land():
    g = json.loads((BASE / "assets" / "natural_earth_50m.geojson").read_text(encoding="utf-8"))
    polys = []
    for f in g["features"]:
        geo = f["geometry"]
        parts = geo["coordinates"] if geo["type"] == "MultiPolygon" else [geo["coordinates"]]
        for part in parts:
            polys.append(part[0])        # 바깥 고리만
    return polys


def _proj_factory(points, pad):
    lats = [p["lat"] for p in points]
    lons = [p["lon"] for p in points]
    la0, la1, lo0, lo1 = min(lats), max(lats), min(lons), max(lons)
    clat = (la0 + la1) / 2
    k = math.cos(math.radians(clat))                    # 위도에 따른 가로 보정
    dlat = max(la1 - la0, 0.5) * (1 + pad * 2)
    dlon = max((lo1 - lo0) * k, 0.5) * (1 + pad * 2)
    span = max(dlat, dlon)                              # 정사각형 지도
    cx, cy = (lo0 + lo1) / 2, clat
    top, bot = 150, S - 40
    side = min(S - 40, bot - top)
    ox, oy = (S - side) / 2, top

    def proj(lat, lon):
        x = ox + side / 2 + (lon - cx) * k / span * side
        y = oy + side / 2 - (lat - cy) / span * side
        return x, y
    return proj, (ox, oy, ox + side, oy + side)


def frame_route(spec, p):
    pts = spec["points"]
    proj, box = _proj_factory(pts, float(spec.get("pad") or 0.45))
    im = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(im)
    _title(d, spec.get("title"))
    map_im = Image.new("RGB", (S, S), SEA)
    md = ImageDraw.Draw(map_im)
    x0, y0, x1, y1 = box
    for ring in _land():
        pp = [proj(c[1], c[0]) for c in ring]
        if max(q[0] for q in pp) < x0 - 50 or min(q[0] for q in pp) > x1 + 50 or max(q[1] for q in pp) < y0 - 50 or min(q[1] for q in pp) > y1 + 50:
            continue
        if len(pp) > 2:
            md.polygon(pp, fill=LAND, outline=LAND_EDGE)
    im.paste(map_im.crop((int(x0), int(y0), int(x1), int(y1))), (int(x0), int(y0)))
    d.rectangle((x0, y0, x1, y1), outline=(70, 84, 124), width=3)
    xy = [proj(q["lat"], q["lon"]) for q in pts]
    # 구간 길이 → 진행도에 따라 선이 그어진다
    seg = [math.dist(xy[i], xy[i + 1]) for i in range(len(xy) - 1)]
    total = sum(seg) or 1
    run = _ease(p / 0.8) * total
    drawn = [xy[0]]
    acc = 0.0
    head = xy[0]
    for i, L in enumerate(seg):
        if run >= acc + L:
            drawn.append(xy[i + 1])
            head = xy[i + 1]
        else:
            f = max(run - acc, 0) / max(L, 1e-6)
            head = (xy[i][0] + (xy[i + 1][0] - xy[i][0]) * f, xy[i][1] + (xy[i + 1][1] - xy[i][1]) * f)
            drawn.append(head)
            break
        acc += L
    if len(drawn) > 1:
        d.line(drawn, fill=RED, width=10, joint="curve")
    for k, (q, pt) in enumerate(zip(xy, pts)):
        reached = (k == 0) or (math.dist(xy[0], head) >= sum(seg[:k]) - 1)
        col = YEL if reached else (90, 100, 140)
        d.ellipse((q[0] - 15, q[1] - 15, q[0] + 15, q[1] + 15), fill=col, outline=WHITE, width=4)
        if reached and pt.get("name"):
            f = _font(48, True)
            tx = q[0] + 26 if q[0] < (x0 + x1) / 2 else q[0] - 26
            _text_c(d, (tx, q[1] - 36), pt["name"], f, WHITE, anchor="lm" if q[0] < (x0 + x1) / 2 else "rm", stroke=4)
    if p < 0.97:
        d.ellipse((head[0] - 13, head[1] - 13, head[0] + 13, head[1] + 13), fill=WHITE)
    lab = str(spec.get("label") or "")
    if lab and p > 0.55:
        a = _ease((p - 0.55) / 0.3)
        _text_c(d, (S // 2, y1 - 56), lab, _fit(lab, 92, S - 120), _alpha_mix(YEL, BG, a), stroke=5)
    return im



# ------------------------------------------------------------------ 막대 비교
def frame_bars(spec, p):
    """rows: [{"label","value","unit"}] 같은 단위의 값을 가로 막대로 비교(최대값 기준). 막대가 차례로 자라며 숫자가 올라간다."""
    im = Image.new("RGB", (S, S), BG)
    d = ImageDraw.Draw(im)
    _title(d, spec.get("title"))
    rows = (spec.get("rows") or [])[:4]
    n = max(len(rows), 1)
    vmax = float(spec.get("max") or max([float(r.get("value") or 0) for r in rows] + [1]))
    top, bot = 190, S - 80
    band = (bot - top) / n
    cols = [SKY, RED, YEL, (120, 220, 140)]
    for k, r in enumerate(rows):
        a = _ease((p - k * 0.18) / 0.6)
        cy = top + band * k
        v = float(r.get("value") or 0)
        lab = str(r.get("label") or "")
        _text_c(d, (90, cy + 36), lab, _fit(lab, 60, S - 180), WHITE, anchor="lm", stroke=3)
        by = cy + 86
        bh = min(120, band * 0.42)
        d.rounded_rectangle((90, by, S - 90, by + bh), 14, fill=(34, 44, 76))
        w = max((S - 180) * (v / vmax) * a, 18)
        d.rounded_rectangle((90, by, 90 + w, by + bh), 14, fill=cols[k % 4])
        txt = _fmt(v * a, int(r.get("dec") or 0)) + (" " + str(r.get("unit") or "") if r.get("unit") else "")
        _text_c(d, (S - 100, by + bh + 40), txt, _fit(txt, 78, S - 200), cols[k % 4], anchor="rm", stroke=3)
    return im

KINDS = {"counter": frame_counter, "timeline": frame_timeline, "route": frame_route, "bars": frame_bars}


def frame(spec, p):
    return KINDS[spec["kind"]](spec, p)


# ------------------------------------------------------------------ 검증
def _nums(s):
    return [x.replace(",", "") for x in re.findall(r"\d[\d,]*\.?\d*", str(s or ""))]


def verify(spec, narration):
    """화면에 쓰는 숫자(100 미만의 한 자리 순번 제외)가 대본에 있는지. 맞으면 True"""
    if spec.get("kind") not in KINDS:
        return False
    nar = set(_nums(narration))
    nar_all = re.sub(r"[,\s]", "", narration)
    texts = [spec.get("title"), spec.get("label")]
    for r in spec.get("rows") or []:
        texts += [r.get("label"), r.get("unit"), r.get("text")]
        v = r.get("value")
        if v is not None and float(v) >= 10:
            s1 = f"{int(v)}" if float(v) == int(v) else f"{v}"
            if s1 not in nar and s1 not in nar_all:
                return False
    for e in spec.get("events") or []:
        texts += [e.get("when"), e.get("text")]
    for t in texts:
        for n in _nums(t):
            if len(n) >= 2 and n not in nar and n not in nar_all:
                return False
    if spec["kind"] == "route":
        if len(spec.get("points") or []) < 2:
            return False
    return True


def preview(spec, out, ps=(0.15, 0.5, 1.0)):
    ims = [frame(spec, p).resize((500, 500)) for p in ps]
    sheet = Image.new("RGB", (500 * len(ims), 500))
    for i, m in enumerate(ims):
        sheet.paste(m, (500 * i, 0))
    sheet.save(out)
