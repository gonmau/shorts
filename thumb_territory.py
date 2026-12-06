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

def make(out):
    im = bg(); d = ImageDraw.Draw(im)
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle((0, 0, W, 330), fill=(0, 0, 0, 70)); im.alpha_composite(sh); d = ImageDraw.Draw(im)
    f1, f2, f3, f4 = _font(150), _font(128), _font(54), _font(40)
    stroke(d, (50, 18), "돼지 한 마리", f1, (255, 226, 0), 14)
    stroke(d, (50, 180), "전쟁 직전?", f2, (255, 255, 255), 14)
    p = pig(300); im.alpha_composite(p, (W - 340, 14)); d = ImageDraw.Draw(im)
    # 6곳 이름표
    names = ["샌후안 제도", "한스 섬", "하니시 제도", "매튜·헌터 섬", "쿠릴 네 섬", "세우타·멜리야"]
    cols = [(86, 222, 255), (255, 214, 10), (255, 92, 214)]
    x0, y0, cw, ch, g = 40, 372, 392, 118, 20
    for i, n in enumerate(names):
        r, c = divmod(i, 3)
        x, y = x0 + c * (cw + g), y0 + r * (ch + g)
        d.rounded_rectangle((x, y, x + cw, y + ch), 26, fill=(10, 20, 50, 235), outline=cols[c], width=6)
        d.ellipse((x + 14, y + 22, x + 88, y + 96), fill=cols[c], outline=(0, 0, 0), width=4)
        d.text((x + 51, y + 59), str(i + 1), font=f3, fill=(0, 0, 0), anchor="mm")
        d.text((x + 104, y + 59), n, font=f4, fill=(255, 255, 255), anchor="lm")
    stroke(d, (W // 2, 665), "작은 땅 하나로 세계가 맞선 6곳", _font(46), (255, 255, 255), 8, "mm")
    im.convert("RGB").save(out, quality=93)

if __name__ == "__main__":
    make("thumb_custom/territory.png")
