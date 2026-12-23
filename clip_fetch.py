"""스톡 영상(Pixabay Videos, 무료·저작권 걱정 없는 라이선스) 한 편을 받아 둔다.
item["clip_query"] (영어 검색어)가 있을 때 build_video 가 훅 구간에 깐다. 받은 파일은 이미지 폴더의 clip_hook.mp4."""
import os
import requests

API = "https://pixabay.com/api/videos/"


def fetch(query, dest, min_dur=4, max_dur=40):
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key or not query:
        return None
    r = requests.get(API, params={"key": key, "q": query, "per_page": 20, "safesearch": "true"}, timeout=30)
    r.raise_for_status()
    for h in r.json().get("hits", []):
        if not (min_dur <= int(h.get("duration") or 0) <= max_dur):
            continue
        v = h.get("videos", {})
        for size in ("medium", "large", "small"):
            u = (v.get(size) or {}).get("url")
            if u:
                data = requests.get(u, timeout=120)
                data.raise_for_status()
                dest.write_bytes(data.content)
                return {"source": "pixabay-video", "user": h.get("user", ""), "page": h.get("pageURL", ""), "id": h.get("id"), "query": query}
    return None
