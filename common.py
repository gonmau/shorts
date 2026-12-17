# -*- coding: utf-8 -*-
"""파이프라인 공통 함수 (DB 입출력, 문장 분리, 폴더 이름 등)."""
import json
import dedupe_guard
import os
import re
import unicodedata
from pathlib import Path

DB_PATH = Path("facts_db.json")


_MEDIA_KEYS = (("video_path_v6", "videos"), ("audio_path_v2", "audio"), ("timing_path_v2", "audio"))
_DIR_OK = {}


def _fix_media_paths(db):
    """폴더를 다른 곳(외장하드 등)으로 옮기면 DB에 적힌 옛 절대경로(C:\\...)가 틀어진다.
    옛 폴더가 없으면 이 폴더의 videos/ audio/ 안에 같은 이름의 파일이 있는지 보고 그 경로로 바꾼다 (폴더 존재 여부만 캐시해 느려지지 않음)."""
    import os
    for f in db:
        for k, sub in _MEDIA_KEYS:
            v = f.get(k)
            if not v:
                continue
            sv = str(v).replace("\\", "/")
            d = os.path.dirname(sv)
            if not d:
                continue
            ok = _DIR_OK.get(d)
            if ok is None:
                ok = _DIR_OK[d] = os.path.isdir(d)
            if ok:
                continue
            cand = os.path.join(sub, os.path.basename(sv))
            if os.path.exists(cand):
                f[k] = cand
    return db


def _repair_db_text(text):
    """깨진 facts_db.json을 고쳐 본다: 끝에 남은 쉼표 제거 → 잘린 파일은 마지막 완전한 소재까지만 살림. 실패하면 None."""
    t = re.sub(r",(\s*[}\]])", r"\1", text)
    try:
        return json.loads(t)
    except Exception:
        pass
    # 잘렸거나 뒤에 쓰레기가 붙은 경우: 최상위 배열의 완전한 원소까지만
    try:
        dec = json.JSONDecoder()
        i = t.index("[") + 1
        out = []
        while True:
            while i < len(t) and t[i] in " \r\n\t,":
                i += 1
            if i >= len(t) or t[i] == "]":
                break
            try:
                obj, i = dec.raw_decode(t, i)
            except Exception:
                break
            out.append(obj)
        return out or None
    except Exception:
        return None


def load_db():
    try:
        with DB_PATH.open("r", encoding="utf-8") as f:
            return _fix_media_paths(json.load(f))
    except json.JSONDecodeError as e:
        # 파일이 깨졌을 때(동시 저장·수동 편집 실수 등): 자동 복구 시도 (깨진 원본은 .broken 으로 보관)
        raw = DB_PATH.read_text(encoding="utf-8", errors="replace")
        fixed = _repair_db_text(raw)
        if fixed is None:
            bak = Path(str(DB_PATH) + ".bak")
            if bak.exists():
                try:
                    fixed = json.loads(bak.read_text(encoding="utf-8"))
                    print(f"[경고] {DB_PATH} 복구 실패 → 백업(.bak)으로 대체")
                except Exception:
                    fixed = None
        if fixed is None:
            raise RuntimeError(f"{DB_PATH} 가 깨져서 읽을 수 없습니다 ({e}). GitHub의 facts_db.json 을 받아 덮어쓰거나, update_code 후 파일을 지우고 다시 실행하세요.") from e
        DB_PATH.with_suffix(".broken.json").write_text(raw, encoding="utf-8")
        save_db(fixed)
        print(f"[경고] {DB_PATH} 가 깨져 있어 자동 복구했습니다 (원본: {DB_PATH.with_suffix('.broken.json')}, 소재 {len(fixed)}개)")
        return _fix_media_paths(fixed)


def save_db(db):
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=".facts_", suffix=".tmp", dir=str(DB_PATH.resolve().parent))   # 프로세스마다 다른 임시 파일 (동시 저장 시 섞임 방지)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(db, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, DB_PATH)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def split_sentences(text):
    """대본을 문장 단위로 나눈다. 핵심 문구의 문장 번호(1부터)가 이 분리 기준을 따른다."""
    parts = re.split(r"(?<=[.!?。！？])\s+|\n+", str(text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def strip_marks(text):
    """핵심 문구의 *강조* 표시를 제거한 글자 수 계산용 텍스트."""
    return str(text or "").replace("*", "").strip()


def safe_country(item):
    raw = str(item.get("country") or item.get("나라") or item.get("title") or "unknown").strip()
    normalized = unicodedata.normalize("NFKC", raw).strip()
    return re.sub(r"\s+", " ", normalized)


def safe_dirname(text):
    return re.sub(r'[<>:"/\\|?*]', "_", str(text)).strip()


def visual_dir(base_dir, idx, item):
    """장면 이미지 폴더: visuals/0056_국가명"""
    return Path(base_dir) / "visuals" / f"{idx:04d}_{safe_dirname(safe_country(item))}"


def upload_state(item):
    """업로드 구분: 업로드(공개/비공개/일부공개) · 영상완료(미업로드) · '' (영상 없음)"""
    if item.get("youtube_id"):
        pv = {"public": "공개", "private": "비공개", "unlisted": "일부공개"}.get(item.get("youtube_privacy"), "")
        return f"업로드({pv})" if pv else "업로드"
    if item.get("video_path_v6") or item.get("status_v6") == "video_done":
        return "영상완료(미업로드)"
    return ""


def priority_order(db, indices):
    """culture-curate 가 매긴 점수 순서로 소재를 먼저 처리: 상위(curate_top) → 점수 높은 순 → 점수 없음은 번호 순.
    점수가 없는 DB면 번호 순 그대로. PRIORITY_TOP=0 이면 사용 안 함"""
    idx = list(indices)
    if os.environ.get("PRIORITY_TOP", "1") == "0":
        return idx
    def key(i):
        f = db[i]
        sc = f.get("curate_score")
        return (0 if f.get("curate_top") else 1, -(sc if isinstance(sc, (int, float)) else 0), i)
    return sorted(idx, key=key)


def rap_covered(db):
    """랩 버전이 이미 업로드된 원본 소재 번호 집합 (같은 주제를 일반 버전으로 또 만들어 올리지 않게 선별/자동 제작에서 뺀다)."""
    return {f.get("rap_of") for f in db if f.get("rap") and f.get("youtube_id") and f.get("rap_of") is not None}


def pending_render(db, start=0, include_wait=False):
    """영상이 아직 안 만들어진, 대본이 끝난 소재의 (index, item) 목록 (DB 순서)."""
    out = []
    _cov = rap_covered(db)
    for i in priority_order(db, range(len(db))):
        f = db[i]
        if i < start or i in _cov:      # 랩 버전이 이미 올라간 원본은 일반 버전으로 또 만들지 않는다 (필요하면 번호를 직접 지정)
            continue
        if f.get("video_path_v6") or f.get("status_v6") == "video_done":
            continue
        _d = dedupe_guard.dup_of(db, i)
        if _d is not None:       # 같은 문서로 이미 올라간 소재가 있으면 만들지 않는다 (정말 또 만들려면 allow_dup=True)
            if not f.get("dup_of"):
                print(f"  [중복 건너뜀] #{i} {f.get('topic')} ← 이미 올라간 #{_d}")
            f["dup_of"] = _d
            continue
        if f.get("image_wait") and not include_wait:
            continue    # AI 이미지가 아직 다 안 만들어진 소재(한도 초과로 중단): 완성될 때까지 영상으로 만들지 않는다 (대체 카드로 낮은 품질 영상이 나가는 것 방지)
        if f.get("rap"):
            continue    # 랩 복제 소재는 랩 전용 흐름(rap_short.py / 🎤 랩 탭)에서만 만든다. 일반 자동 제작에 섞이면 일반 영상으로 올라간다
        if f.get("status") not in ("scripted", "tts_done"):
            continue
        if f.get("review_needed") and not f.get("review_ok") and os.environ.get("HOLD_REVIEW", "1") != "0":
            continue    # 점검(근거·구조)에서 두 번 고쳐도 통과 못 한 대본은 사람이 검수하기 전엔 영상으로 만들지 않는다
        out.append((i, f))
    return out


def license_url(lic):
    """CC 라이선스 이름('CC BY 2.0', 'CC BY-SA 4.0')을 라이선스 문서 링크로. CC0/퍼블릭도메인/모르면 빈 문자열."""
    if re.search(r"(?:[ -])(sa|nc|nd)\b", str(lic or ""), re.I):   # SA/NC/ND 는 BY 문서 링크를 붙이면 틀리므로 링크 없음
        return ""
    m = re.match(r"\s*cc[ -]by(?:[ -](\d\.\d))?", str(lic or ""), re.I)
    if m:
        return f"https://creativecommons.org/licenses/by/{m.group(1) or '4.0'}/"
    if str(lic or "").lower().startswith("cc0"):
        return "https://creativecommons.org/publicdomain/zero/1.0/"
    return ""


def image_credit_lines(item):
    """유튜브 설명란에 넣을 사진 출처. Pixabay는 한 줄, Wikimedia Commons는 사진마다 작성자/라이선스/링크."""
    cr = (item.get("image_credits") or []) + (item.get("edit_credits") or [])
    has_pix = any(c.get("source", "pixabay") == "pixabay" for c in cr) or (not cr and item.get("image_source") == "pixabay")
    com = sorted((c for c in cr if c.get("source") in ("commons", "openverse")), key=lambda c: c.get("scene", 0))
    lines = []
    if has_pix:
        lines.append("Photos: Pixabay (pixabay.com)")
    if com:
        lines.append("Photos from Wikimedia Commons / Openverse (cropped/zoomed):")
        for c in com:
            lic = c.get("license", "")
            lic_url = license_url(lic)
            lines.append(f'- "{c.get("title", "")}" by {c.get("user", "")}, {lic}' + (f" ({lic_url})" if lic_url else "")
                         + f' - {c.get("page", "")}')
    if any(c.get("source") == "ai" for c in cr):
        lines.append("Some illustrations were generated with AI (altered/synthetic content).")
    usr = [c for c in cr if c.get("source") == "user" and str(c.get("license") or "").strip()
           and not str(c.get("license")).lower().startswith("cc0") and (c.get("user") or c.get("page"))]
    if usr:
        lines.append("Other photos (cropped/zoomed):")
        for c in sorted(usr, key=lambda c: c.get("scene", 0)):
            lic = c.get("license", "")
            lic_url = license_url(lic)
            lines.append(f'- "{c.get("title", "") or "Photo"}" by {c.get("user", "") or "unknown"}, {lic}' + (f" ({lic_url})" if lic_url else "")
                         + (f' - {c.get("page", "")}' if c.get("page") else ""))
    return lines


def credit_label(item):
    """영상 화면(이미지 아래)에 쓸 짧은 출처 문구. 사진 출처가 없으면 빈 문자열. SCREEN_CREDIT=0 이면 화면에는 표시하지 않는다(설명란 출처는 별개)."""
    if os.environ.get("SCREEN_CREDIT", "1") == "0":
        return ""
    cr = (item.get("image_credits") or []) + (item.get("edit_credits") or [])
    names = []
    if any(c.get("source", "pixabay") == "pixabay" for c in cr) or (not cr and item.get("image_source") == "pixabay"):
        names.append("Pixabay")
    if any(c.get("source") == "commons" for c in cr):
        names.append("Wikimedia Commons")
    if any(c.get("source") == "openverse" for c in cr):
        names.append("Openverse")
    return ("Photos: " + " · ".join(names)) if names else ""


FIXED_TAGS = ["세계문화", "해외여행", "이색상식", "문화차이", "세계여행"]
CHANNEL_BLURB = "🌍 세계 각국의 놀라운 문화와 이색 정보를 짧고 재미있게 만나보세요!"


def _tagify(text):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", str(text or ""))


_JOSA = ("들의", "들은", "들이", "들을", "들에", "들과", "에서", "으로", "에게", "까지", "부터", "처럼", "보다", "의", "은", "는", "이", "가", "을", "를", "에", "로", "와", "과", "도", "만")
_NOT_NOUN_END = ("까", "까요", "다", "한", "인", "하는", "되는", "있는", "없는", "같은", "된", "던", "고", "며", "서", "날", "지", "터", "때", "게", "면", "데", "해지")
_STOP = {"왜", "어떻게", "무엇", "어떤", "이상한", "특이한", "사람", "사람들", "나라", "이유", "것", "때", "수", "가장", "정말", "진짜"}


def _noun_tag(w):
    """주제 단어에서 조사를 떼고, 동사/형용사형이나 너무 흔한 말은 버려 '명사 한 단어'만 태그로 쓴다. 못 쓰면 ''."""
    w = _tagify(w)
    if not w or re.fullmatch(r"[0-9A-Za-z]+", w):           # 영문/숫자는 그대로 (짧은 것만 제외)
        return w if len(w) >= 3 else ""
    for j in _JOSA:
        if w.endswith(j) and len(w) - len(j) >= 2:
            w = w[: -len(j)]
            break
    if re.search(r"(부터|까지|에서|으로|처럼|보다)$", w):     # 조사를 떼면 한 글자만 남는 말("때부터")은 명사가 아니다
        return ""
    if w in _STOP or len(w) < 2 or w.endswith(_NOT_NOUN_END):
        return ""
    return w


def youtube_tags(item):
    """해시태그 목록(# 없이): 나라 + 핵심 명사 + 고정 태그, 중복 제거. 대본에서 뽑은 명사(item['hashtags'])가 있으면 그것을 쓴다."""
    tags = [_tagify(item.get("country"))]
    given = [_tagify(x) for x in (item.get("hashtags") or []) if _tagify(x)]
    if given:
        tags += given[:5]
        tags += FIXED_TAGS[:3]
    else:
        for w in str(item.get("topic", "")).replace("/", " ").replace(",", " ").split():
            w = _noun_tag(w)
            if w:
                tags.append(w)
        tags = tags[:4]    # 주제 단어에서 뽑은 말은 어설픈 것이 많아 적게만 쓴다
        tags += FIXED_TAGS
    out, seen = [], set()
    for t in tags:
        if t and t.lower() not in seen and len(t) <= 30:
            seen.add(t.lower())
            out.append(t)
    return out[:9]


def youtube_meta(item):
    """유튜브에 올릴 제목/설명. 자동 업로드와 디스코드 알림이 같은 문구를 쓴다.
    제목: 나라 이름이 없으면 앞에 붙여 검색에 걸리게 함. 설명: 훅 -> 본문 -> 반전 -> 채널 소개 -> 해시태그.
    """
    title = " ".join(filter(None, [item.get("title_line1"), item.get("title_line2")])) or item.get("topic", "")
    country = str(item.get("country", "")).strip()
    if country and country not in title:
        title = f"{country} {title}"
    title = re.sub(r"\s*[?？]+", "", title).strip() if not item.get("title_user_edited") else title   # 물음표 제목은 조회가 낮았다(중앙값 103 vs 337) → 올릴 때 제거
    title = title[:100].rstrip()   # 제목에는 #Shorts 를 붙이지 않는다 (설명 끝 해시태그에만 둔다)

    parts = []
    if item.get("hook"):
        parts.append(f"🎯 {item['hook']}")
    if item.get("body"):
        parts.append(str(item["body"]).strip())
    if item.get("twist"):
        parts.append(f"💡 {str(item['twist']).strip()}")
    try:
        import series
        _sl = series.desc_line(item)
        if _sl:
            parts.append(_sl)
    except Exception:
        pass
    parts.append(CHANNEL_BLURB)
    credit = image_credit_lines(item)
    if credit:
        parts.append("\n".join(credit))
    tags = youtube_tags(item)
    parts.append(" ".join("#" + t for t in tags) + " #Shorts")
    return title, "\n\n".join(parts)
