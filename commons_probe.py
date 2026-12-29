# -*- coding: utf-8 -*-
"""Wikimedia Commons 카테고리/파일에서 쓸 수 있는 사진 후보를 모아 번호 시트로 만든다 (이미지 검수 후 실사 사진 직접 고르기).
후보는 my_images/cuts_manifest.json 의 <소재>_<장면> 항목에 저장 -> cuts.py --pick 1029_5=3 로 고른다.
  python commons_probe.py --idx 1029 --scene 5 --cats "Gurning,Egremont Crab Fair" --files "Wonderferret gurns (cropped).jpg" --out /tmp/img_check"""
import argparse
import io
import json
from pathlib import Path

import requests
from PIL import Image, ImageDraw

import commons
from cuts import MANIFEST, MY, cut_name

HEAD = {"User-Agent": commons.UA}


def _info(s, titles):
    out = []
    for i in range(0, len(titles), 40):
        r = s.get(commons.API, params={"action": "query", "format": "json", "titles": "|".join(titles[i:i + 40]), "prop": "imageinfo",
                                        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1400}, headers=HEAD, timeout=40)
        r.raise_for_status()
        out += list(((r.json().get("query") or {}).get("pages") or {}).values())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--idx", type=int, required=True)
    ap.add_argument("--scene", required=True, help="장면 번호 (쉼표로 여러 개)")
    ap.add_argument("--cats", default="")
    ap.add_argument("--files", default="", help="파일 이름(쉼표 구분, File: 없이)")
    ap.add_argument("--out", default="cuts_out")
    a = ap.parse_args()
    s = requests.Session()
    titles = []
    for c in [x.strip() for x in a.cats.split(",") if x.strip()]:
        if c.startswith("s:"):      # s:검색어 -> 파일 제목/설명 검색 (최대 40개)
            j = s.get(commons.API, params={"action": "query", "format": "json", "list": "search", "srsearch": c[2:] + " filetype:bitmap",
                                           "srnamespace": 6, "srlimit": 40}, headers=HEAD, timeout=40).json()
            titles += [m["title"] for m in (j.get("query") or {}).get("search", [])]
            continue
        cm = ""
        while True:
            p = {"action": "query", "format": "json", "list": "categorymembers", "cmtitle": f"Category:{c}", "cmtype": "file", "cmlimit": 100}
            if cm:
                p["cmcontinue"] = cm
            j = s.get(commons.API, params=p, headers=HEAD, timeout=40).json()
            titles += [m["title"] for m in (j.get("query") or {}).get("categorymembers", [])]
            cm = (j.get("continue") or {}).get("cmcontinue", "")
            if not cm or len(titles) > 150:
                break
    titles = ["File:" + x.strip() for x in a.files.split(",") if x.strip()] + titles      # 직접 지정한 파일을 맨 앞에
    titles = list(dict.fromkeys(titles))
    print(f"파일 {len(titles)}개 조회")
    cands = []
    for pg in _info(s, titles):
        info = (pg.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        lic = commons._clean((meta.get("LicenseShortName") or {}).get("value"), 40)
        artist = commons._clean((meta.get("Artist") or {}).get("value"), 80)
        if info.get("mime") not in ("image/jpeg", "image/png") or not info.get("thumburl"):
            continue
        if int(info.get("width") or 0) < 600 or not commons.license_ok(lic):
            continue
        if commons._clean((meta.get("Restrictions") or {}).get("value")) or str((meta.get("NonFree") or {}).get("value", "")).lower() == "true":
            continue
        if lic.lower().startswith("cc by") and not artist:
            continue
        cands.append({"source": "commons", "id": f"c:{pg.get('pageid')}", "thumb": info["thumburl"], "url": info["thumburl"],
                      "user": artist or "Public domain / CC0", "license": lic, "title": commons._clean(pg.get("title", "").replace("File:", ""), 90),
                      "page": info.get("descriptionurl", "")})
    cands = cands[:30]
    print(f"쓸 수 있는 후보 {len(cands)}개")
    MY.mkdir(exist_ok=True)
    man = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    for sc_ in [int(x) for x in a.scene.split(",") if x.strip()]:
        man[cut_name(a.idx, sc_)] = {"query": "commons probe", "cands": cands}
    MANIFEST.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    TW, TH, COLS = 330, 250, 6
    rows = (len(cands) + COLS - 1) // COLS or 1
    sh = Image.new("RGB", (COLS * TW, rows * (TH + 44) + 30), (22, 22, 28))
    d = ImageDraw.Draw(sh)
    d.text((6, 6), f"장면 {a.scene} 후보 (pick: {a.idx}_장면=번호)", fill=(255, 226, 0))
    for k, c in enumerate(cands):
        x, y = (k % COLS) * TW, 30 + (k // COLS) * (TH + 44)
        try:
            im = Image.open(io.BytesIO(s.get(c["thumb"], headers=HEAD, timeout=40).content)).convert("RGB")
            im.thumbnail((TW - 6, TH))
            sh.paste(im, (x + 3, y))
        except Exception:
            pass
        d.rectangle((x + 3, y, x + 30, y + 22), fill=(0, 0, 0))
        d.text((x + 8, y + 5), str(k + 1), fill=(255, 255, 255))
        d.text((x + 3, y + TH + 4), c["title"][:44], fill=(210, 210, 220))
        d.text((x + 3, y + TH + 20), f"{c['license']} · {c['user'][:24]}", fill=(150, 200, 255))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sh.save(out / f"probe_{a.idx}.jpg", quality=82)


if __name__ == "__main__":
    main()
