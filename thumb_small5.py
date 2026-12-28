# -*- coding: utf-8 -*-
"""롱폼 「작은 것 하나가 바꾼 5가지 사건」 전용 썸네일 1280x720: 소재 5칸(사진) + 큰 핵심 문구 + 칸마다 '작은 것' 이름표"""
from PIL import Image, ImageDraw
import textfix  # noqa
from layout import _font

W, H = 1280, 720
CAP = ["편지 한 통", "감시선 한 척", "기름띠 하나", "불씨 하나", "단위 하나"]
L1, L2 = "작은 것 하나가", "큰 사건을 바꿨다"
YEL, RED = (255, 226, 0), (235, 40, 40)


def _cover(im, w, h):
    sc = max(w / im.width, h / im.height)
    im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))))
    l, t = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((l, t, l + w, t + h))


def _fit(d, text, maxw, start):
    sz = start
    while sz > 24:
        f = _font(sz)
        if d.textlength(text, font=f) <= maxw:
            return f
        sz -= 4
    return _font(24)


def _stroke(d, xy, t, f, fill, sw, anchor="mm"):
    d.text(xy, t, font=f, fill=fill, stroke_width=sw, stroke_fill=(0, 0, 0), anchor=anchor)


def make_hero(paths, out, lang="ko"):
    n = 5
    cw = W // n
    im = Image.new("RGB", (W, H), (12, 14, 24))
    for i in range(n):
        try:
            src = Image.open(paths[i]).convert("RGB")
        except Exception:
            src = Image.new("RGB", (cw, H), (40, 50, 80))
        im.paste(_cover(src, cw, H), (i * cw, 0))
    im = im.convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    po = ov.load()
    for y in range(H):         # 위·아래를 어둡게 해서 글씨가 또렷하게
        a = 0
        if y < 300:
            a = int(185 * (1 - y / 300) ** 0.9)
        elif y > 500:
            a = int(215 * ((y - 500) / 220) ** 0.9)
        for x in range(W):
            po[x, y] = (0, 0, 0, a)
    im.alpha_composite(ov)
    d = ImageDraw.Draw(im)
    for i in range(1, n):      # 칸 구분선
        d.rectangle((i * cw - 3, 0, i * cw + 3, H), fill=(255, 255, 255))
    f1, f2 = _fit(d, L1, 1180, 122), _fit(d, L2, 1180, 122)
    _stroke(d, (W // 2, 74), L1, f1, YEL, 14)
    _stroke(d, (W // 2, 196), L2, f2, (255, 255, 255), 14)
    w2 = int(d.textlength(L2, font=f2))
    d.rounded_rectangle((W // 2 - w2 // 2, 196 + int(f2.size * 0.62), W // 2 + w2 // 2, 196 + int(f2.size * 0.62) + 10), 6, fill=RED)
    for i in range(n):
        cx = i * cw + cw // 2
        d.ellipse((cx - 30, 548, cx + 30, 608), fill=YEL, outline=(0, 0, 0), width=4)
        d.text((cx, 578), str(i + 1), font=_font(40), fill=(0, 0, 0), anchor="mm")
        _stroke(d, (cx, 650), CAP[i], _fit(d, CAP[i], cw - 24, 50), (255, 255, 255), 7)
    im.convert("RGB").save(out, quality=93)


if __name__ == "__main__":
    import sys
    cols = [(120, 60, 40), (40, 90, 140), (20, 60, 110), (150, 90, 30), (110, 40, 120)]
    ps = []
    for i, c in enumerate(cols):
        p = f"/tmp/t{i}.png"
        Image.effect_noise((800, 450), 60).convert("RGB").point(lambda v, c=c: min(255, v // 2 + 60)).save(p)
        ps.append(p)
    make_hero(ps, sys.argv[1] if len(sys.argv) > 1 else "/tmp/thumb_test.png")
