# -*- coding: utf-8 -*-
"""소재 한 편의 장면 이미지를 번호·출처·대본 문장과 함께 한 장 시트로 만든다 (영상 렌더링 전 이미지 검수용).
  python image_sheet.py --index 1029 --out /tmp/img_check"""
import argparse
import glob
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from common import load_db, visual_dir

BASE = Path(__file__).resolve().parent
CELL, CAP, GAP, COLS = 380, 130, 14, 5


def _font(sz):
    for p in glob.glob("/usr/share/fonts/**/NotoSansCJK*Bold*.tt*", recursive=True) + glob.glob("/usr/share/fonts/**/NotoSansCJK*.tt*", recursive=True):
        try:
            return ImageFont.truetype(p, sz)
        except Exception:
            continue
    return ImageFont.load_default()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", type=int, required=True)
    ap.add_argument("--out", default="img_check_out")
    a = ap.parse_args()
    db = load_db()
    item = db[a.index]
    import ai_images
    texts = ai_images.scene_texts(item)
    fol = visual_dir(BASE, a.index, item)
    cred = {c.get("scene"): c for c in (item.get("image_credits") or [])}
    n = len(texts)
    rows = (n + COLS - 1) // COLS
    W = COLS * CELL + (COLS + 1) * GAP
    H = 70 + rows * (CELL + CAP + GAP) + GAP
    sheet = Image.new("RGB", (W, H), (24, 24, 28))
    d = ImageDraw.Draw(sheet)
    d.text((GAP, 14), f"#{a.index} {item.get('country','')} / {item.get('title_line1','')} {item.get('title_line2','')}  (장면 {n}장)", font=_font(34), fill=(255, 255, 255))
    fb, fs = _font(26), _font(20)
    for i in range(n):
        k = i + 1
        r, c = divmod(i, COLS)
        x = GAP + c * (CELL + GAP)
        y = 70 + r * (CELL + CAP + GAP)
        p = fol / f"scene_{k:02d}.png"
        if p.exists():
            im = Image.open(p).convert("RGB")
            w, h = im.size
            s = min(w, h)
            im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)).resize((CELL, CELL))
            sheet.paste(im, (x, y))
        else:
            d.rectangle([x, y, x + CELL, y + CELL], fill=(60, 20, 20))
            d.text((x + 20, y + CELL // 2), "이미지 없음", font=fb, fill=(255, 120, 120))
        src = (cred.get(k) or {}).get("source") or ("?" if p.exists() else "-")
        tag = {"ai": "AI", "pixabay": "Pixabay", "commons": "Commons"}.get(src, src)
        d.rectangle([x, y, x + 150, y + 36], fill=(0, 0, 0))
        d.text((x + 8, y + 3), f"{k} · {tag}", font=fb, fill=(255, 220, 60) if tag == "AI" else (120, 220, 255))
        for j, line in enumerate(textwrap.wrap(texts[i], 24)[:4]):
            d.text((x, y + CELL + 6 + j * 28), line, font=fs, fill=(235, 235, 235))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"sheet_{a.index}.png"
    sheet.save(f)
    print("시트:", f, sheet.size)


if __name__ == "__main__":
    main()
