# -*- coding: utf-8 -*-
"""롱폼 「작은 땅 6곳」 전용 썸네일 1280x720 (직접 그림: 돼지 + 큰 후크 + 6곳 이름표)"""
import math, random
from PIL import Image, ImageDraw, ImageFilter
import textfix  # noqa
from layout import _font

W, H = 1280, 720
def stroke(d, xy, t, f, fill, sw=10, anchor="la"):
    d.text(xy, t, font=f, fill=fill, stroke_width=sw, stroke_fill=(0, 0, 0), anchor=anchor)

def bg():
    im = Image.new("RGB", (W, H))
    px = im.load()
    for y in range(H):
        for x in range(W):
            t = (x / W * .4 + y / H * .6)
            px[x, y] = (int(8 + 20 * t), int(40 + 70 * (1 - t)), int(110 + 90 * (1 - t)))
    im = im.convert("RGBA")
    d = ImageDraw.Draw(im)
    rnd = random.Random(3)
    for _ in range(26):   # 물결
        x, y = rnd.randint(0, W), rnd.randint(380, H)
        d.arc((x, y, x + 120, y + 30), 200, 340, fill=(255, 255, 255, 40), width=3)
    # 섬들 (작은 땅)
    isl = Image.new("RGBA", (W, H), (0, 0, 0, 0)); idr = ImageDraw.Draw(isl)
    for cx, cy, r in [(980, 560, 70), (1100, 620, 45), (860, 640, 40), (1180, 520, 30)]:
        idr.ellipse((cx - r * 1.6, cy - r * .5, cx + r * 1.6, cy + r * .5), fill=(236, 214, 150, 255))
        idr.ellipse((cx - r * .9, cy - r * .55, cx + r * .9, cy + r * .1), fill=(86, 170, 90, 255))
    im.alpha_composite(isl)
    return im

def pig(size):
    s = size; im = Image.new("RGBA", (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    pink, dark, snout = (255, 160, 190), (200, 80, 120), (255, 120, 160)
    d.polygon([(s*.18, s*.30), (s*.12, s*.02), (s*.40, s*.18)], fill=pink, outline=(0, 0, 0))
    d.polygon([(s*.82, s*.30), (s*.88, s*.02), (s*.60, s*.18)], fill=pink, outline=(0, 0, 0))
    d.ellipse((s*.06, s*.12, s*.94, s*.96), fill=pink, outline=(0, 0, 0), width=8)
    for ex in (.32, .68):
        d.ellipse((s*(ex-.09), s*.34, s*(ex+.09), s*.34+s*.18), fill=(255, 255, 255), outline=(0, 0, 0), width=5)
        d.ellipse((s*(ex-.04), s*.39, s*(ex+.04), s*.39+s*.10), fill=(0, 0, 0))
    # 화난 눈썹
    d.line((s*.20, s*.28, s*.40, s*.35), fill=(0, 0, 0), width=10)
    d.line((s*.80, s*.28, s*.60, s*.35), fill=(0, 0, 0), width=10)
    d.ellipse((s*.28, s*.56, s*.72, s*.88), fill=snout, outline=(0, 0, 0), width=7)
    for nx in (.41, .59):
        d.ellipse((s*(nx-.05), s*.66, s*(nx+.05), s*.78), fill=dark)
    return im

T = {
    "ko": ("돼지 한 마리", "전쟁 직전?", ["샌후안 제도", "한스 섬", "하니시 제도", "매튜·헌터 섬", "쿠릴 네 섬", "세우타·멜리야"], "작은 땅 하나로 세계가 맞선 6곳"),
    "en": ("ONE PIG", "NEAR WAR?", ["San Juan Islands", "Hans Island", "Hanish Islands", "Matthew & Hunter", "4 Kuril Islands", "Ceuta & Melilla"], "6 tiny lands the world fought over"),
    "ja": ("豚1匹で", "開戦寸前?", ["サンファン諸島", "ハンス島", "ハニシュ諸島", "マシュー・ハンター島", "北方四島", "セウタ・メリリャ"], "小さな土地をめぐり世界が対立した6か所"),
    "id": ("SATU BABI", "HAMPIR PERANG?", ["Kep. San Juan", "Pulau Hans", "Kep. Hanish", "Matthew & Hunter", "4 Pulau Kuril", "Ceuta & Melilla"], "6 tanah kecil yang diperebutkan dunia"),
}


def fit(d, text, maxw, start):
    sz = start
    while sz > 22:
        f = _font(sz)
        if d.textlength(text, font=f) + 28 <= maxw:
            return f
        sz -= 4
    return _font(22)


def make(out, lang="ko"):
    l1, l2, names, foot = T[lang]
    im = bg(); d = ImageDraw.Draw(im)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle((0, 0, W, 330), fill=(0, 0, 0, 70)); im.alpha_composite(sh); d = ImageDraw.Draw(im)
    f1, f2, f3 = fit(d, l1, 880, 150), fit(d, l2, 880, 128), _font(54)
    stroke(d, (50, 18), l1, f1, (255, 226, 0), 14)
    stroke(d, (50, 180), l2, f2, (255, 255, 255), 14)
    p = pig(300); im.alpha_composite(p, (W - 340, 14)); d = ImageDraw.Draw(im)
    # 6곳 이름표
    cols = [(86, 222, 255), (255, 214, 10), (255, 92, 214)]
    x0, y0, cw, ch, g = 40, 372, 392, 118, 20
    for i, n in enumerate(names):
        r, c = divmod(i, 3)
        x, y = x0 + c * (cw + g), y0 + r * (ch + g)
        d.rounded_rectangle((x, y, x + cw, y + ch), 26, fill=(10, 20, 50, 235), outline=cols[c], width=6)
        d.ellipse((x + 14, y + 22, x + 88, y + 96), fill=cols[c], outline=(0, 0, 0), width=4)
        d.text((x + 51, y + 59), str(i + 1), font=f3, fill=(0, 0, 0), anchor="mm")
        d.text((x + 104, y + 59), n, font=fit(d, n, cw - 120, 40), fill=(255, 255, 255), anchor="lm")
    stroke(d, (W // 2, 665), foot, fit(d, foot, 1200, 46), (255, 255, 255), 8, "mm")
    im.convert("RGB").save(out, quality=93)

def _cover(im, w, h):
    sc = max(w / im.width, h / im.height)
    im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))))
    l, t = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((l, t, l + w, t + h))


def make_hero(paths, out, lang="ko"):
    """실제 사진을 쓰는 썸네일: 큰 배경(첫 소재 사진) + 큰 후크 + 6곳 작은 사진 + 빨간 '6곳' 배지.
    paths = 소재 6개의 대표 사진 경로 (없으면 그림 버전으로 대체)"""
    l1, l2, names, foot = T[lang]
    ims = []
    for p in paths:
        try:
            ims.append(Image.open(p).convert("RGB"))
        except Exception:
            ims.append(None)
    if not ims or ims[0] is None:
        return make(out, lang)
    im = _cover(ims[0], W, H).convert("RGBA")
    g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gp = g.load()
    for x in range(W):          # 왼쪽이 어둡고 오른쪽은 사진이 보이게
        a = int(215 * max(0.0, 1 - x / (W * 0.85)) ** 1.1)
        for y in range(H):
            gp[x, y] = (6, 10, 28, a)
    im.alpha_composite(g)
    bt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(bt).rectangle((0, H - 250, W, H), fill=(0, 0, 0, 150))
    im.alpha_composite(bt)
    d = ImageDraw.Draw(im)
    f1, f2 = fit(d, l1, 900, 150), fit(d, l2, 900, 150)
    stroke(d, (44, 22), l1, f1, (255, 226, 0), 14)
    stroke(d, (44, 190), l2, f2, (255, 255, 255), 14)
    d.rounded_rectangle((52, 190 + int(f2.size * 1.42), 52 + min(820, int(d.textlength(l2, font=f2))), 190 + int(f2.size * 1.42) + 14), 7, fill=(235, 40, 40))
    # 6곳 배지
    d.ellipse((W - 250, 22, W - 36, 236), fill=(228, 32, 40), outline=(255, 255, 255), width=10)
    d.text((W - 143, 112), "6" if lang != "ko" else "6곳", font=_font(96 if lang == "ko" else 120), fill="white", anchor="mm", stroke_width=5, stroke_fill=(0, 0, 0))
    if lang != "ko":
        d.text((W - 143, 192), {"en": "PLACES", "ja": "か所", "id": "TEMPAT"}[lang], font=_font(36), fill="white", anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0))
    # 아래 6곳 사진
    n = 6
    cw, gap = 190, 14
    x0 = (W - (cw * n + gap * (n - 1))) // 2
    y0 = H - 232
    for i in range(n):
        x = x0 + i * (cw + gap)
        src = ims[i] if i < len(ims) and ims[i] is not None else None
        tile = _cover(src, cw, 150) if src is not None else Image.new("RGB", (cw, 150), (40, 60, 100))
        m = Image.new("L", (cw, 150), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, cw - 1, 149), 20, fill=255)
        im.paste(tile.convert("RGBA"), (x, y0), m)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((x, y0, x + cw, y0 + 150), 20, outline=(255, 255, 255), width=4)
        d.ellipse((x - 8, y0 - 14, x + 48, y0 + 42), fill=(255, 214, 10), outline=(0, 0, 0), width=4)
        d.text((x + 20, y0 + 14), str(i + 1), font=_font(36), fill=(0, 0, 0), anchor="mm")
        nm = names[i]
        fnm = fit(d, nm, cw - 6, 30)
        d.text((x + cw // 2, y0 + 150 + 22), nm, font=fnm, fill="white", anchor="mm", stroke_width=4, stroke_fill=(0, 0, 0))
    im.convert("RGB").save(out, quality=93)


if __name__ == "__main__":
    for lg in T:
        make("thumb_custom/territory.png" if lg == "ko" else f"thumb_custom/territory_{lg}.png", lg)
