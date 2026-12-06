# -*- coding: utf-8 -*-
"""영토·국경·전쟁 소재의 첫 장면용 지도 이미지 (1000x1000). 해당 나라를 색칠하고 남한 크기를 같은 축척으로 비교해 보여 준다.
map_data/world.json = Natural Earth 기반 나라 윤곽(datasets/geo-countries, ODC PDDL)을 단순화한 것.
사용: make_map(item, dest) -> True/False   /  wanted(item) -> 지도 장면이 어울리는 소재인가"""
import json
import math
import os
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

import textfix  # noqa: F401
import country_codes as CC
from layout import _font

SIZE = 1000
_W = None
COLORS = [(255, 112, 67), (38, 198, 218), (255, 213, 79), (186, 104, 200)]
KEYWORDS = re.compile(r"영토|영유권|국경|분쟁|전쟁|섬|제국|조약|합병|점령|독립|식민|병합|해협|반도|국가 크기|면적")


def _world():
    global _W
    if _W is None:
        _W = json.load(open(Path(__file__).with_name("map_data") / "world.json", encoding="utf-8"))
    return _W


def _spec(item, idx=None):
    """map_data/specs.json 의 소재별 지정 {번호: {countries, point:[경도,위도,라벨], zoom}} (없으면 자동)"""
    try:
        sp = json.load(open(Path(__file__).with_name("map_data") / "specs.json", encoding="utf-8"))
        return sp.get(str(idx if idx is not None else item.get("_idx", "")), {}) or {}
    except Exception:
        return {}


def wanted(item, idx=None):
    if item.get("map_first") is False or _spec(item, idx).get("skip"):
        return False
    if item.get("map_first"):
        return True
    if os.environ.get("MAP_FIRST", "1") != "1":
        return False
    blob = " ".join(str(item.get(k) or "") for k in ("topic", "title", "verify_note", "category"))
    cs = codes(item, idx)
    if not (KEYWORDS.search(blob) and cs):
        return False
    if _spec(item, idx).get("countries"):
        return True
    named = " ".join(str(item.get(k) or "") for k in ("topic", "title"))    # 잘못된 지도가 더 나쁘다: 주제에 나라 이름이 직접 나올 때만 자동 적용
    return any(CC.NAMES.get(c, ("",))[0] and CC.NAMES[c][0] in named for c in cs)


def codes(item, idx=None):
    """강조할 나라 코드 (소재의 country + 주제/대본에 나온 나라 이름, 최대 4개)"""
    out = []
    for part in re.split(r"[,/·、]|\s+및\s+", str(item.get("country") or "")):
        c = CC.country_code(part.strip())
        if c and c not in out:
            out.append(c)
    blob = " ".join(str(item.get(k) or "") for k in ("topic", "title"))
    for c, (ko, _en) in CC.NAMES.items():
        if c not in out and len(ko) >= 2 and c in _world() and re.search(r"(?<![가-힣])" + re.escape(ko), blob):
            out.append(c)
    spec = _spec(item, idx)
    if spec.get("countries"):
        out = list(spec["countries"])
    if item.get("map_countries"):
        out = [c for c in item["map_countries"] if c in _world()]
    return [c for c in out if c in _world()][:4]


def _main_polys(polys):
    """한 나라에서 본토 근처 조각만 (해외 영토가 화면을 늘리지 않게)"""
    def area(p):
        xs, ys = zip(*p)
        return (max(xs) - min(xs)) * (max(ys) - min(ys))
    big = max(polys, key=area)
    bx, by = sum(x for x, _ in big) / len(big), sum(y for _, y in big) / len(big)
    return [p for p in polys if abs(sum(x for x, _ in p) / len(p) - bx) < 45 and abs(sum(y for _, y in p) / len(p) - by) < 35 and area(p) > .05] or [big]


def _bbox(polys):
    xs = [x for p in polys for x, _ in p]
    ys = [y for p in polys for _, y in p]
    return min(xs), min(ys), max(xs), max(ys)


def make_map(item, dest, idx=None):
    cs = codes(item, idx)
    if not cs:
        return False
    W = _world()
    spec = _spec(item, idx)
    pt = item.get("map_point") or spec.get("point")
    if spec.get("zoom"):
        item = dict(item, map_zoom=spec["zoom"])        # [경도, 위도, 라벨] 직접 지정 (작은 섬 등)
    allp = [p for c in cs for p in _main_polys(W[c]["p"])]
    x0, y0, x1, y1 = _bbox(allp)
    if pt:
        x0, y0, x1, y1 = min(x0, pt[0] - 3), min(y0, pt[1] - 3), max(x1, pt[0] + 3), max(y1, pt[1] + 3)
        if item.get("map_zoom"):
            r = float(item["map_zoom"]); x0, x1, y0, y1 = pt[0] - r, pt[0] + r, pt[1] - r, pt[1] + r
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    k = math.cos(math.radians(max(-70, min(70, cy))))
    span = max((x1 - x0) * k * 1.45, (y1 - y0) * 1.45, 10)
    span = min(span, 170)
    sc = SIZE / span                                  # 도(°)당 픽셀 (세로 기준), 가로는 k 보정

    def P(x, y):
        return (SIZE / 2 + (x - cx) * k * sc, SIZE / 2 - (y - cy) * sc)

    S = 2
    im = Image.new("RGB", (SIZE * S, SIZE * S), (14, 34, 66))
    d = ImageDraw.Draw(im)
    for yy in range(0, SIZE * S, 4):   # 바다 그라데이션
        t = yy / (SIZE * S)
        d.line([(0, yy), (SIZE * S, yy)], fill=(int(12 + 14 * t), int(40 + 22 * t), int(82 + 24 * t)), width=4)
    cx_in = lambda pl: any(-SIZE * .3 < P(x, y)[0] < SIZE * 1.3 and -SIZE * .3 < P(x, y)[1] < SIZE * 1.3 for x, y in pl[::max(1, len(pl) // 12)])
    for c, v in W.items():                                # 배경 나라
        if c in cs:
            continue
        for pl in v["p"]:
            if cx_in(pl):
                d.polygon([(a * S, b * S) for a, b in (P(x, y) for x, y in pl)], fill=(58, 74, 104), outline=(98, 116, 148))
    for i, c in enumerate(cs):                            # 강조 나라
        col = COLORS[i % len(COLORS)]
        for pl in W[c]["p"]:
            d.polygon([(a * S, b * S) for a, b in (P(x, y) for x, y in pl)], fill=col, outline=(255, 255, 255))
    im = im.resize((SIZE, SIZE), Image.LANCZOS)
    d = ImageDraw.Draw(im, "RGBA")
    fl = _font(54)
    for i, c in enumerate(cs):                            # 나라 이름표
        mp = _main_polys(W[c]["p"]); bb = _bbox([max(mp, key=lambda p: (max(x for x, _ in p) - min(x for x, _ in p)) * (max(y for _, y in p) - min(y for _, y in p)))])
        lx, ly = P((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        name = CC.NAMES.get(c, (W[c]["n"],))[0]
        if not (70 < lx < SIZE - 70 and 60 < ly < SIZE - 60):
            continue
        d.text((lx, ly), name, font=fl, fill=(255, 255, 255), stroke_width=7, stroke_fill=(0, 0, 0), anchor="mm")
    if pt:                                                # 핵심 지점 표시
        px, py = P(pt[0], pt[1])
        for r, a in ((46, 70), (30, 120)):
            d.ellipse([px - r, py - r, px + r, py + r], outline=(255, 235, 59, a + 60), width=5)
        d.ellipse([px - 11, py - 11, px + 11, py + 11], fill=(255, 235, 59), outline=(0, 0, 0), width=3)
        if len(pt) > 2 and pt[2]:
            d.text((px, py + 74), str(pt[2]), font=_font(46), fill=(255, 235, 59), stroke_width=7, stroke_fill=(0, 0, 0), anchor="mm")
    kp = _main_polys(W["KR"]["p"]) if "KR" in W else []
    kb = _bbox(kp) if kp else (0, 0, 0, 0)
    if kp and "KR" not in cs and 40 < (kb[3] - kb[1]) * sc < 230:        # 남한 크기 비교 (같은 축척, 너무 작거나 크면 생략)
        kc = ((kb[0] + kb[2]) / 2, (kb[1] + kb[3]) / 2)
        kk = math.cos(math.radians(kc[1])); ox, oy = SIZE - 150, SIZE - 150
        kd = ImageDraw.Draw(im, "RGBA")
        kd.rounded_rectangle([ox - 130, oy - 130, ox + 130, oy + 150], 24, fill=(0, 0, 0, 150))
        for pl in kp:
            kd.polygon([(ox + (x - kc[0]) * k * sc, oy + (kc[1] - y) * sc) for x, y in pl], fill=(120, 230, 150), outline=(255, 255, 255))
        kd.text((ox, oy + 118), "남한 크기", font=_font(36), fill=(255, 255, 255), stroke_width=5, stroke_fill=(0, 0, 0), anchor="mm")
    im.save(dest)
    return True


if __name__ == "__main__":
    import sys
    from common import load_db
    db = load_db()
    for idx in map(int, sys.argv[1:]):
        it = db[idx]
        print(idx, it.get("country"), codes(it, idx), wanted(it, idx), make_map(it, f"/tmp/map_{idx}.png", idx))
