"""시리즈 '사건 파일' 번호·끝 예고 문장. TTS 직전에 narration 끝에 붙인다(이미 붙였으면 건너뜀).
- 번호는 처음 붙일 때 정해 저장(series_no) → 영상 순서가 바뀌어도 번호는 유지
- 끝 문장: [작성자 한마디(author_note)] + '사건 파일, N번째 기록이었습니다. 다음 기록은 ○○입니다.'
- 끄기: 환경변수 SERIES=0 또는 item['no_series']=True
"""
import os, re

NAME = os.environ.get("SERIES_NAME", "사건 파일")
_ONES = ["", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉"]
_TENS = {1: "열", 2: "스무", 3: "서른", 4: "마흔", 5: "쉰", 6: "예순", 7: "일흔", 8: "여든", 9: "아흔"}


def ko_ordinal(n):
    """1→첫, 2→두, 5→다섯, 11→열한, 20→스무 (n번째 앞에 붙는 말)"""
    if n == 1:
        return "첫"
    t, o = divmod(n, 10)
    if n >= 100:
        return f"{n}"
    if t == 0:
        return _ONES[o]
    if o == 0:
        return _TENS[t]
    return (_TENS[t] if t != 2 else "스물") + _ONES[o]


def in_series(f):
    return (os.environ.get("SERIES", "1") != "0" and not f.get("no_series") and not f.get("rap")
            and (f.get("quality") or f.get("manual_verified"))
            and str(f.get("created_at") or "") >= os.environ.get("SERIES_FROM", "2026-12-17"))   # 12/17 이후 새로 만든 '사건 파일' 소재만


def next_no(db):
    return max([int(f.get("series_no") or 0) for f in db] + [0]) + 1


def short_title(f):
    t = " ".join(filter(None, [f.get("title_line1"), f.get("title_line2")])) or f.get("topic", "")
    return re.sub(r"\s+", " ", t).strip()


def next_topic(db, idx):
    try:
        import common
        for i, f in common.pending_render(db):
            if i > idx and in_series(f) and not f.get("series_no"):
                return short_title(f)
    except Exception:
        pass
    return ""


def tail(db, idx, f):
    no = f.get("series_no")
    parts = []
    if f.get("author_note"):
        parts.append(str(f["author_note"]).strip())
    parts.append(f"{NAME}, {ko_ordinal(no)} 번째 기록이었습니다.")
    nt = next_topic(db, idx)
    if nt:
        f["series_next"] = nt
        parts.append(f"다음 기록은 \u201c{nt}\u201d입니다.")
    else:
        parts.append("다음 기록도 이어집니다.")
    return " ".join(parts)


def stamp(db, idx):
    """narration 끝에 시리즈 문장 추가. 바꿨으면 True."""
    f = db[idx]
    if not in_series(f) or f.get("series_stamped") or not f.get("narration"):
        return False
    if not f.get("series_no"):
        f["series_no"] = next_no(db)
    f["series_base"] = f["narration"]
    f["narration"] = f["narration"].rstrip() + " " + tail(db, idx, f)
    f["series_stamped"] = True
    f["cta_text"] = "다음 기록 · " + f["series_next"] if f.get("series_next") else "다음 사건 기록도 이어집니다"
    if len(f["cta_text"]) > 22:
        f["cta_text"] = "다음 기록도 이어집니다"
    return True


def desc_line(f):
    if f.get("series_no"):
        return f"📁 {NAME} #{f['series_no']}" + (f" · 다음 기록: {f['series_next']}" if f.get("series_next") else "")
    return ""
