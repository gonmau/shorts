# -*- coding: utf-8 -*-
"""핵심 실제 사진 1장: 위키백과 문서의 대표 사진(없으면 Commons 검색)을 받아 AI 이미지 위에 액자처럼 잠깐 얹는다.
라이선스는 commons.license_ok (CC0 / 퍼블릭 도메인 / CC BY / CC BY-SA) 만. 작성자·라이선스·링크는 item['edit_credits'] 로 설명란에 자동 표기된다.
끄기: 환경변수 KEY_PHOTO=0 (기본 켬).  소재별: item['key_photo']='off' 또는 item['key_photo_query']='검색어'(직접 지정)."""
import os
import re
from pathlib import Path

import requests

import commons

CACHE = Path(os.environ.get("KEY_PHOTO_DIR", "key_photos"))
WIKI_API = "https://en.wikipedia.org/w/api.php"
UA = commons.UA


def enabled(item):
    if str(item.get("key_photo") or "").lower() in ("off", "0", "false"):
        return False
    return os.environ.get("KEY_PHOTO", "1") != "0"


def _meta_credit(session, file_title):
    """Commons 파일 제목 -> (다운로드 URL, 크레딧). 라이선스가 안 맞으면 None."""
    r = session.get(commons.API, params={
        "action": "query", "format": "json", "titles": file_title, "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1400}, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    pages = (r.json().get("query") or {}).get("pages") or {}
    for p in pages.values():
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        lic = commons._clean((meta.get("LicenseShortName") or {}).get("value"), 40)
        if info.get("mime") not in ("image/jpeg", "image/png") or not info.get("thumburl"):
            return None
        if int(info.get("width") or 0) < 700:
            return None
        if not commons.license_ok(lic) or commons._clean((meta.get("Restrictions") or {}).get("value")):
            return None
        if str((meta.get("NonFree") or {}).get("value", "")).lower() == "true":
            return None
        artist = commons._clean((meta.get("Artist") or {}).get("value"), 80)
        if lic.lower().startswith("cc by") and not artist:
            return None
        return info["thumburl"], {"scene": 0, "source": "commons", "user": artist or "Public domain / CC0", "license": lic,
                                  "title": commons._clean(p.get("title", "").replace("File:", ""), 90), "page": info.get("descriptionurl", ""), "note": "key photo"}
    return None


def _lead_image(session, wiki_title):
    r = session.get(WIKI_API, params={"action": "query", "format": "json", "titles": wiki_title, "prop": "pageimages",
                                      "piprop": "name", "redirects": 1}, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    for p in ((r.json().get("query") or {}).get("pages") or {}).values():
        if p.get("pageimage"):
            return "File:" + p["pageimage"]
    return None


_SKIP = re.compile(r"(logo|icon|flag|map|symbol|commons-logo|wiki|stub|seal|coat[_ ]of[_ ]arms|diagram|chart|signature|blank|question|edit-|ambox|padlock|crystal|folder|increase|decrease|steady)", re.I)


def _article_images(session, wiki_title, limit=40):
    r = session.get(WIKI_API, params={"action": "query", "format": "json", "titles": wiki_title, "prop": "images",
                                      "imlimit": limit, "redirects": 1}, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    out = []
    for p in ((r.json().get("query") or {}).get("pages") or {}).values():
        for im in p.get("images") or []:
            t = im.get("title", "")
            if t.lower().endswith((".jpg", ".jpeg", ".png")) and not _SKIP.search(t):
                out.append(t)
    return out


def fetch_many(item, key, maxn=3):
    """핵심 사진을 최대 maxn장 받아 [경로, ...] 로. 대표 사진 → 문서 안 다른 사진 → Commons 검색 순.
    item['edit_credits'] 에 출처를 넣는다."""
    CACHE.mkdir(exist_ok=True)
    s = requests.Session()
    q = str(item.get("key_photo_query") or "").strip()
    cands, credits, paths = [], [], []
    try:
        if not q and item.get("wiki_title"):
            lead = _lead_image(s, item["wiki_title"])
            if lead:
                cands.append(lead)
            cands += [t for t in _article_images(s, item["wiki_title"]) if t not in cands]
        seen = set()
        for ft in cands:
            if len(paths) >= maxn:
                break
            if ft in seen:
                continue
            seen.add(ft)
            got = _meta_credit(s, ft)
            if got:
                paths.append(_save(s, got, key, len(paths)))
                credits.append(got[1])
        if len(paths) < maxn:
            qq = q or str(item.get("wiki_title") or "").replace("_", " ")
            if qq:
                for c in commons.search_many(s, qq, maxn - len(paths)) if hasattr(commons, "search_many") else [commons.search(s, qq)]:
                    if c and len(paths) < maxn and c["title"] not in [x["title"] for x in credits]:
                        got = (c["url"], {"scene": 0, "source": "commons", "user": c["artist"], "license": c["license"],
                                          "title": c["title"], "page": c["page"], "note": "key photo"})
                        paths.append(_save(s, got, key, len(paths)))
                        credits.append(got[1])
    except Exception as e:
        print(f"  핵심 사진 일부 건너뜀 ({type(e).__name__}: {e})")
    paths = [p for p in paths if p]
    credits = credits[:len(paths)]
    if not paths:
        return []
    item["edit_credits"] = [c for c in (item.get("edit_credits") or []) if c.get("note") != "key photo"] + credits
    for c in credits:
        print(f"  핵심 사진: {c['title']} ({c['license']}, {c['user']})")
    return paths


def _save(session, got, key, n):
    import io
    from PIL import Image
    url, credit = got
    try:
        r = session.get(url, headers={"User-Agent": UA}, timeout=60)
        r.raise_for_status()
        dest = CACHE / f"{key}_{n}.jpg"
        Image.open(io.BytesIO(r.content)).convert("RGB").save(dest, quality=90)
        return dest
    except Exception as e:
        print(f"  사진 받기 실패 ({e})")
        return None


def fetch(item, key):
    p = fetch_many(item, key, 1)
    return p[0] if p else None


def card(path, caption="Photo: Wikimedia Commons"):
    """사진 + 아래 작은 출처 띠를 한 장의 PNG 로"""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(path).convert("RGB")
    w = 900
    h = min(int(im.height * w / im.width), 700)
    im = im.resize((w, int(im.height * w / im.width)))
    if im.height > h:
        top = (im.height - h) // 2
        im = im.crop((0, top, w, top + h))
    band = 46
    out = Image.new("RGB", (w, im.height + band), (255, 255, 255))
    out.paste(im, (0, 0))
    d = ImageDraw.Draw(out)
    font = None
    for fp in ("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(fp):
            font = ImageFont.truetype(fp, 26)
            break
    d.text((16, im.height + 8), caption, fill=(90, 90, 100), font=font)
    p = Path(path).with_suffix(".card.png")
    out.save(p)
    return p
