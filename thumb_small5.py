# -*- coding: utf-8 -*-
"""롱폼 「작은 것 하나가 바꾼 5가지 사건」 전용 썸네일 1280x720.
한 장의 그림: 아주 작은 불씨(왼쪽 아래) 뒤로 거대한 폭발 불길이 번지는 대비 + 큰 핵심 문구 + 5가지 키워드 띠 (소재를 칸으로 나누지 않음)"""
import math, random
from PIL import Image, ImageDraw, ImageFilter
import textfix  # noqa
from layout import _font

W, H = 1280, 720
YEL, RED = (255, 226, 0), (235, 40, 40)
TAGS = ["편지 한 통", "감시선 한 척", "기름띠 하나", "불씨 하나", "단위 하나"]
L1, L2, L3 = "작은 것 하나가", "큰 사건을", "바꿨다"


def _stroke(d, xy, t, f, fill, sw, anchor="la"):
    d.text(xy, t, font=f, fill=fill, stroke_width=sw, stroke_fill=(0, 0, 0), anchor=anchor)


def _glow(size, cx, cy, r, col, alpha):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((cx - r, cy - r, cx + r, cy + r), fill=col + (alpha,))
    return im.filter(ImageFilter.GaussianBlur(r * 0.45))


def background():
    im = Image.new("RGBA", (W, H), (8, 8, 16, 255))
    rnd = random.Random(11)
    # 거대한 폭발 불길 (오른쪽, 화면의 절반 이상)
    for _ in range(60):
        cx, cy = rnd.gauss(930, 130), rnd.gauss(340, 120)
        r = rnd.randint(90, 230)
        t = rnd.random()
        col = (255, int(60 + 160 * t), int(10 + 30 * t))
        im.alpha_composite(_glow((W, H), cx, cy, r, col, rnd.randint(110, 220)))
    im.alpha_composite(_glow((W, H), 930, 340, 200, (255, 240, 170), 255))
    im.alpha_composite(_glow((W, H), 930, 340, 110, (255, 255, 235), 255))
    # 연기
    for _ in range(18):
        cx, cy = rnd.gauss(940, 170), rnd.gauss(90, 60)
        im.alpha_composite(_glow((W, H), cx, cy, rnd.randint(90, 190), (25, 22, 30), rnd.randint(90, 170)))
    # 아래쪽 어둡게
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    p = sh.load()
    for y in range(H):
        a = int(230 * max(0, (y - 380) / 340) ** 1.1) if y > 380 else 0
        for x in range(W):
            p[x, y] = (0, 0, 0, a)
    im.alpha_composite(sh)
    # 불똥
    d = ImageDraw.Draw(im)
    for _ in range(70):
        x, y = rnd.gauss(900, 260), rnd.gauss(300, 200)
        r = rnd.choice([2, 3, 3, 4])
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, rnd.randint(170, 240), 80, 230))
    return im


def spark(im, cx, cy):
    """아주 작은 불씨 + 눈에 띄는 빨간 동그라미"""
    im.alpha_composite(_glow((W, H), cx, cy, 46, (255, 190, 60), 230))
    d = ImageDraw.Draw(im)
    d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=(255, 250, 210))
    d.ellipse((cx - 38, cy - 38, cx + 38, cy + 38), outline=RED, width=7)
    return im


def _photo_bg(paths):
    """실제 폭발 사진(소재 4번 텍사스시티)을 오른쪽 가득 + 왼쪽 글씨 쪽은 어둡게. 없으면 None"""
    try:
        src = Image.open(paths[3]).convert("RGB")
    except Exception:
        return None
    sc = max(W / src.width, H / src.height)
    src = src.resize((max(1, int(src.width * sc)), max(1, int(src.height * sc))))
    l, t = (src.width - W) // 2, (src.height - H) // 2
    im = src.crop((l, t, l + W, t + H)).convert("RGBA")
    g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gp = g.load()
    for x in range(W):
        a = int(225 * max(0.0, 1 - x / (W * 0.78)) ** 0.9)
        for y in range(H):
            gp[x, y] = (6, 8, 20, a)
    im.alpha_composite(g)
    bt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(bt).rectangle((0, H - 110, W, H), fill=(0, 0, 0, 170))
    im.alpha_composite(bt)
    return im


def make_hero(paths, out, lang="ko"):
    im = _photo_bg(paths) or background()
    sx, sy = 640, 585          # 아주 작은 불씨 (빨간 동그라미로 강조)
    im = spark(im, sx, sy)
    d = ImageDraw.Draw(im)
    # 문구: 작은 글씨 → 거대한 글씨 (크기 대비가 곧 주제)
    _stroke(d, (48, 36), L1, _font(76), YEL, 9)
    _stroke(d, (48, 120), L2, _font(150), (255, 255, 255), 16)
    f3 = _font(190)
    _stroke(d, (48, 290), L3, f3, YEL, 18)
    w3 = int(d.textlength(L3, font=f3))
    bb = d.textbbox((48, 290), L3, font=f3, anchor="la")
    d.rounded_rectangle((52, bb[3] + 14, 52 + w3, bb[3] + 26), 6, fill=RED)
    # 하단 키워드 띠 (사진 칸이 아니라 한 줄 태그)
    x = 40
    for i, t in enumerate(TAGS):
        f = _font(38)
        tw = int(d.textlength(t, font=f))
        d.rounded_rectangle((x, 640, x + tw + 50, 700), 30, fill=(0, 0, 0, 200), outline=YEL if i % 2 == 0 else (255, 255, 255), width=4)
        d.text((x + 25 + tw // 2, 670), t, font=f, fill="white", anchor="mm")
        x += tw + 50 + 14
    im.convert("RGB").save(out, quality=93)


if __name__ == "__main__":
    import sys
    make_hero([], sys.argv[1] if len(sys.argv) > 1 else "/tmp/thumb_test.png")
