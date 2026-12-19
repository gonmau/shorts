# -*- coding: utf-8 -*-
"""같은 소재(영어 위키백과 문서 기준)가 이미 채널에 올라가 있으면 새로 만들거나 올리지 않게 막는다.
- '올라감' = youtube_id 가 있고 채널에서 사라지지 않은 것(yt_missing 아님). 비공개든 공개든 동일하게 취급.
- 유튜브에서 삭제된 영상(yt_missing)은 올라간 것으로 치지 않으므로, 삭제 뒤 다시 만들 수 있다.
- 풀어야 할 때: 소재에 allow_dup=True (또는 redo 번호 지정)."""
import re


def norm(w):
    return re.sub(r"[^a-z0-9]", "", str(w or "").lower())


def _live(f):
    return bool(f.get("youtube_id")) and not f.get("yt_missing") and not f.get("rap")


def uploaded_map(db):
    m = {}
    for i, f in enumerate(db):
        w = norm(f.get("wiki_title"))
        if w and _live(f):
            m.setdefault(w, i)
    return m


def dup_of(db, idx):
    """idx 소재와 같은 문서로 이미 올라간 다른 소재 번호 (없으면 None)."""
    f = db[idx]
    if f.get("allow_dup") or f.get("rap") or _live(f):      # 랩 버전은 원본과 같은 문서라도 별도 영상
        return None
    w = norm(f.get("wiki_title"))
    if not w:
        return None
    j = uploaded_map(db).get(w)
    return j if j is not None and j != idx else None


def wiki_taken(db, q, wiki_title):
    """새 소재 후보(wiki_title)가 facts_db(거절·삭제 제외 올라간 것/만든 것) 또는 품질 DB 진행 중 항목과 겹치는지 -> 사유 문자열 또는 ''"""
    w = norm(wiki_title)
    if not w:
        return ""
    for i, f in enumerate(db):
        if norm(f.get("wiki_title")) == w and (_live(f) or f.get("status") in ("scripted", "tts_done", "video_done", "verified", "deep_src") and not f.get("yt_missing")):
            return f"facts_db #{i} (이미 {'올라감' if _live(f) else '만들어짐'})"
    for x in q or []:
        if norm(x["seed"].get("wiki_title")) == w and x.get("status") not in ("dropped", "rejected"):
            return f"품질 DB #{x['id']}"
    return ""
