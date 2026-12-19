# -*- coding: utf-8 -*-
"""랩 버전 쇼츠: 기존 소재의 대본을 '문장 1:1'로 랩 가사로 바꾼 복제 소재를 DB 끝에 만들고, 영상이 완성되면 비트를 깔아 준다.
 1) python rap_short.py make --index 649             -> 새 소재 번호 N 출력 (대본=랩 가사, 사실·숫자 유지, 이미지·핵심 문구 자리는 원본과 같음)
 2) 평소 파이프라인 그대로: fetch_images / generate_tts (TTS_RATE=+8% 권장) / build_video / make_thumbnail --index N
 2.4) python rap_short.py flow --index N [--bpm 92]  (권장: 단어별로 읽어 16분음표에 얹는 끊어 읽기 랩. generate_tts 대신/뒤에 실행하면 음성·타이밍을 덮어씀)
 2.5) python rap_short.py align --index N [--bpm 92]  (음성 만든 직후, 영상 합성 전: 줄을 비트 격자에 맞춰 늘이고/여백 줄 - 이게 있어야 랩 박자가 남)
 3) python rap_short.py beat --index N [--bpm 92]    -> 영상 음성 밑에 합성 비트(킥·스네어·하이햇·베이스)를 깔고 video_path_v6 를 새 파일로 교체
원본 소재는 건드리지 않는다. 복제 소재는 제목 2줄째가 '랩으로 듣는 이야기', rap_of 에 원본 번호가 남는다."""
import argparse, json, os, re, subprocess, sys, tempfile
from pathlib import Path
from common import split_sentences

DROP = ["thumb_ok", "thumb_err", "upload_kind", "youtube_privacy", "youtube_publish_at", "yt_title", "yt_missing", "yt_views", "yt_pct", "yt_sec", "prev_youtube_id", "upload_cleared_ts", "dubbed", "thumb_opts", "audio_path_v2", "timing_path_v2", "tts_voice_v2", "status_tts_v2", "srt_path", "video_path_v6", "status_v6", "youtube_id", "uploaded_at", "image_credits",
        "image_queries_done", "image_source", "thumb_scene", "review_needed", "review_ok", "curate_score", "curate_note", "history", "jp_title", "en_title"]

def ko_forms(nn):
    """숫자 문자열(쉼표 제거)의 한글 표기 동등형: 3000000 -> 300만, 3백만 / 100000000 -> 1억 (가사에 이렇게 쓰면 숫자를 살린 것으로 본다)"""
    try: v = int(nn)
    except ValueError: return []
    f = []
    if v >= 10000 and v % 10000 == 0:
        m = v // 10000; f.append(f"{m}만")
        if m % 100 == 0: f += [f"{m // 100}백만"] + (["백만"] if m == 100 else [])
        if m % 1000 == 0: f.append(f"{m // 1000}천만")
        if m % 10000 == 0: f.append(f"{m // 10000}억")
    if v >= 1000 and v % 1000 == 0 and v < 10000: f.append(f"{v // 1000}천")
    if v >= 10000 and v % 1000 == 0 and v % 10000: f.append(f"{v // 10000}만 {v % 10000 // 1000}천")
    return f


def numbers(s):
    return re.findall(r"\d[\d,\.]*", str(s))

KO1 = {"1": "한일하나첫", "2": "두이둘", "3": "세삼셋", "4": "네사넷", "5": "다섯오", "6": "여섯육", "7": "일곱칠", "8": "여덟팔", "9": "아홉구", "0": "영공제로"}


def _vow(ch):
    c = ord(ch) - 0xAC00
    if not 0 <= c < 11172: return None
    j = (c % 588) // 28                                              # 중성(모음) 번호
    return {1: 5, 3: 7, 10: 5, 11: 5, 15: 5}.get(j, j)               # ㅐ·ㅔ·ㅙ·ㅚ·ㅞ 는 같은 소리로 취급

def tail_vowels(line, k=2):
    syl = [c for c in re.sub(r"[^가-힣]", "", line)]
    v = [_vow(c) for c in syl[-k:]]
    return tuple(v) if len(v) == k else None

def rhyme_report(rap):
    """2줄씩 짝(1-2, 3-4 ...) 점수: 끝 두 글자 모음 일치 1점, 끝 한 글자 모음만 일치 0.5점. (평균 점수, 점수 낮은(1점 아닌) 쌍 목록)"""
    bad, tot, sc = [], 0, 0.0
    for i in range(0, len(rap) - 1, 2):
        tot += 1; x, y = tail_vowels(rap[i]), tail_vowels(rap[i + 1])
        _w = lambda l: (re.sub(r"[^가-힣0-9A-Za-z]", " ", l).split() or [""])[-1]
        if _w(rap[i]) == _w(rap[i + 1]):              # 같은 말로 끝내는 건 압운이 아니라 반복
            bad.append((i + 1, i + 2)); continue
        if x is not None and x == y: sc += 1
        else:
            if x is not None and y is not None and x[-1] == y[-1]: sc += 0.5
            bad.append((i + 1, i + 2))
    return (sc / tot if tot else 1.0), bad

KO1 = {"1": "한일하나첫", "2": "두이둘", "3": "세삼셋", "4": "네사넷", "5": "다섯오", "6": "여섯육", "7": "일곱칠", "8": "여덟팔", "9": "아홉구", "0": "영공제로"}


def _vow(ch):
    c = ord(ch) - 0xAC00
    if not 0 <= c < 11172: return None
    j = (c % 588) // 28                                              # 중성(모음) 번호
    return {1: 5, 3: 7, 10: 5, 11: 5, 15: 5}.get(j, j)               # ㅐ·ㅔ·ㅙ·ㅚ·ㅞ 는 같은 소리로 취급

def tail_vowels(line, k=2):
    syl = [c for c in re.sub(r"[^가-힣]", "", line)]
    v = [_vow(c) for c in syl[-k:]]
    return tuple(v) if len(v) == k else None

def rhyme_report(rap):
    """2줄씩 짝(1-2, 3-4 ...)의 끝 두 글자 모음이 같은지. 맞는 쌍 비율과 틀린 쌍 목록"""
    bad, tot = [], 0
    for i in range(0, len(rap) - 1, 2):
        tot += 1
        if tail_vowels(rap[i]) is None or tail_vowels(rap[i]) != tail_vowels(rap[i + 1]): bad.append((i + 1, i + 2))
    return (1 - len(bad) / tot if tot else 1.0), bad

def check(orig, rap):
    """(hard, soft, 라임점수, 안 맞는 쌍). hard=줄 수·큰 숫자·지시어 문제(못 씀), soft=한 자리 숫자 누락."""
    k = 2 if len(rap) == 2 * len(orig) else (1 if len(rap) == len(orig) else 0)       # 문장당 가사 2줄(기본) 또는 1줄
    if not k: return f"줄 수 불일치(원문 {len(orig)}문장, 가사 {len(rap)}줄: 문장당 2줄이라 {2 * len(orig)}줄이어야 함)", "", 0.0, []
    soft = ""
    for gi, o in enumerate(orig):
        ls = rap[gi * k:(gi + 1) * k]; r = " ".join(ls)
        if any(not l.strip() for l in ls) or any(len(l) > (34 if k == 2 else 50) for l in ls) or len(r) > max(50, len(o) * 1.5): return f"너무 긺: {r[:30]}", "", 0.0, []
        _new = [w for w in ("하루", "이틀", "사흘", "나흘", "닷새", "엿새", "이레", "여드레", "아흐레", "열흘", "한 달", "두 달", "석 달", "넉 달", "반년", "한 해") if w in r and w not in o]
        if _new: return f"원문에 없는 기간 표현({_new[0]}): {r[:30]} -> 원문의 날짜·기간만 쓰세요", "", 0.0, []
        _ns = {x.replace(",", "") for x in numbers(" ".join(orig))}
        _bad_n = [x for x in numbers(r) if len(x.replace(",", "")) > 1 and x.replace(",", "") not in _ns and not any(x.replace(",", "") in _n or _n in x.replace(",", "") for _n in _ns)]
        if _bad_n: return f"원문에 없는 숫자({_bad_n[0]}): {r[:30]}", "", 0.0, []
        _st = [l for l in ls if re.search(r"([가-힣])[.!?…]*\s+\1[.!?…]*\s*$", l.strip())]      # '달렸다 다.' 처럼 끝 글자를 한 번 더 붙여 억지로 맞춘 줄
        if _st: return f"줄 끝 글자를 반복해 붙임('{_st[0][-8:]}'): 끝말을 자연스러운 다른 단어로 고쳐 쓰세요(같은 글자 덧붙이기 금지)", "", 0.0, []
        bad = [w for w in ("라임", "운율", "박자", "4박", "가사", "비트", "리듬", "랩으로", "rhyme") if w in r and w not in o]
        if bad: return f"작성 지시어({bad[0]})가 가사에 섞임: {r[:30]} -> 이야기 내용만 쓰세요", "", 0.0, []
        for n in numbers(o):
            nn = n.replace(",", "").rstrip(".")
            if nn in r.replace(",", "") or any(x in r for x in ko_forms(nn)): continue
            if len(nn) == 1 and any(w in r for w in KO1.get(nn, "")): continue
            if len(nn) == 1: soft = soft or f"숫자 {n} 누락: {r[:30]}"; continue
            return f"숫자 누락 {n}: {r[:30]}", "", 0.0, []
    ratio, badp = rhyme_report(rap)
    return "", soft, ratio, badp

def fix_numbers(orig, rap):
    """모델이 계속 빠뜨리는 큰 숫자(연도·금액 등)는 원문 표기 그대로(예: 2024년) 줄 앞에 붙여 넣는다. 재시도로 해결 안 되는 경우를 막는 마지막 보정."""
    k = 2 if len(rap) == 2 * len(orig) else (1 if len(rap) == len(orig) else 0)
    if not k: return rap
    out = list(rap)
    for gi, o in enumerate(orig):
        r = " ".join(rap[gi * k:(gi + 1) * k])
        for n in numbers(o):
            nn = n.replace(",", "").rstrip(".")
            if len(nn) > 1 and nn not in r.replace(",", "") and not any(x in r for x in ko_forms(nn)):
                m = re.search(re.escape(n) + r"[가-힣%]{0,2}", o); tok = (m.group(0) if m else nn).rstrip(".")
                out[gi * k] = re.sub(r"^(Yo,\s*)?", lambda mm: (mm.group(1) or "") + tok + " ", out[gi * k], count=1); r += " " + tok
    return out

def valid(orig, rap):
    hard, soft, ratio, bad = check(orig, rap)
    if hard: return hard
    from collections import Counter
    ends = Counter(re.sub(r"[^가-힣]", "", r)[-1:] for r in rap)
    top, cnt = (ends.most_common(1) or [("", 0)])[0]
    if cnt > 2: return f"줄 끝이 '{top}'로 {cnt}번 반복됨: 같은 어미로 끝내지 말고 줄 끝을 명사·핵심 단어로 바꾸고 짝마다 다른 끝소리로 다시 쓰세요"
    if ratio < 0.7: return "라임 부족: 줄 " + ", ".join(f"{a}-{b}" for a, b in bad[:5]) + " 쌍의 끝 두 글자 모음이 서로 달라요. 각 쌍이 같은 소리로 끝나게(예: ~했네/~됐네, ~섬에/~점에) 끝말을 고쳐 다시 쓰세요"
    return soft

PROMPT = """아래는 한국어 쇼츠 대본입니다(문장 {n}개). 이 **내용(사실)만 가져와서** 처음부터 **랩 가사로 새로 쓰세요**. **문장 하나를 가사 2줄(2마디)로 풀어 쓰세요.** 대본 문장을 말만 바꿔 옮기는 번역이 아닙니다.
작사 방식:
- 먼저 대본의 핵심 사실(연도·숫자·이름·사건 순서)을 뽑고, 그 사실을 랩 화자가 직접 들려주는 입말로 풀어 쓰세요. "~입니다/~했습니다" 같은 설명체·문어체 금지. "~했지", "~라네", "그래서 어땠게?" 같은 구어 랩 말투.
- 한 줄에 한 호흡(짧게 끊어서), 군더더기 수식 빼기.
- 비유, 반복, 말장난, 가벼운 추임새("자 들어봐", "그게 다가 아냐")를 써서 리듬을 살리세요. 단 사실은 지어내지 말 것.
- 이야기 순서는 대본과 같게: 원문 i번째 문장의 내용은 그 문장에 배정된 두 줄에 담되, 표현과 어순은 라임과 리듬을 위해 자유롭게 바꿔도 됩니다(어순 도치, 끝말 먼저 정하고 앞말 맞추기 포함).
규칙:
- 반드시 정확히 {m}줄 = 원문 {n}문장 x 2줄. 원문 i번째 문장의 내용 -> 가사 {i2}번째 줄과 그다음 줄(짝). 짝의 첫 줄은 상황·숫자, 둘째 줄은 이어받는 한 방/반응으로 나누면 좋습니다. 한 줄에 사실을 몰아넣지 말고 두 줄에 나눠 담아 내용을 충분히 살리세요.
- 원문의 연도, 숫자, 고유명사, 사실 관계는 빠뜨리거나 바꾸지 말 것. 새 사실·과장 금지.
- 줄마다 4박자로 읽히게(대략 8~18자, 두 줄의 길이를 비슷하게).
- **진짜 압운**: 2줄씩 짝(1-2줄, 3-4줄, 5-6줄 ...)으로 묶고, 짝을 이루는 두 줄은 **끝 두 글자의 모음이 같아야** 합니다. 먼저 짝마다 끝말을 정하세요.
- **어미로 때우지 말 것**: 모든 줄을 "~했네/~었네/~됐네/~했지" 같은 같은 서술 어미로 끝내면 압운이 아니라 민요 같습니다. 줄 끝은 **명사·핵심 단어(예: 섬, 돼지, 전쟁, 1872년, 한 방)** 로 끝내고, 짝마다 끝소리가 달라야 합니다. 같은 끝 글자는 전체에서 2줄까지만.
- 줄 안에서도 소리를 반복(내부 라임, 같은 자음·모음 반복)해 리듬을 만드세요. 줄 길이는 들쭉날쭉하지 않게 비슷하게.
- 마지막 줄은 짧은 한 방(반전 또는 핵심 한마디)으로 끝내세요.
- 첫 줄은 "Yo,"로 시작해도 좋고 마지막 줄은 짧은 마무리 한 마디.
- 가사에 '라임', '박자', '가사', '비트' 같은 작성 지시어를 쓰지 말 것(이야기 내용만).
- 욕설, 비속어 금지. 영어는 전체에서 **2~4곳만** 양념으로: 줄 안에 짧은 영어 구절(1~3단어, 예: "Hit it", "No way", "For real", "That's the story")을 끼우거나 훅 한 줄에 쓰세요. 영어는 쉬운 단어만, 줄 전체를 영어로 쓰지 말 것(한 줄의 절반 이상은 한국어). 영어로 끝나는 줄은 전체에서 1줄까지만. 연도·숫자·고유명사는 영어로 바꾸지 말 것.
- **요즘 힙합 느낌(트랩·드릴 계열)**: 설명문처럼 이어 붙이지 말고, 한 줄은 짧은 문장 하나(대략 8~16자)로 끊어 박자를 살리세요. 줄 끝 소리를 짝끼리 반복하고, 줄 안 강세 단어를 또박또박 발음되는 쉬운 말로 쓰세요.
- **숫자는 펀치라인처럼**: 한 줄에 숫자는 하나만, 그 숫자를 말하는 줄은 짧고 세게 끝내세요. 같은 숫자를 다른 표기로 두 번 늘어놓지 말 것(예: "1,000,000명 3,000,000명 3백만" 같은 나열 금지). 큰 수는 "300만", "백만"처럼 입에 붙는 말로.
- **영어는 자연스러운 추임새로만**("Yo", "Yeah", "For real" 같은 독립 한마디). 명사 앞에 억지로 붙이는 영어("No way 무기") 금지.
- **훅**: 첫 줄의 핵심 한마디(숫자나 이름)를 마지막 줄에서 다시 짧게 되받아 치면 기억에 남습니다. 단 줄 수는 그대로.
- **마지막 줄은 다큐 결론 금지**("~가 아니라 ~였다" 식 해설 X). 반전이나 뼈 있는 한 방으로.
- **끝 글자 덧붙이기 금지**: 라임을 맞추려고 "달렸다 다."처럼 줄 끝 글자를 한 번 더 붙이지 말 것. 줄은 항상 자연스러운 한국어 문장·구절로 끝내세요.
- 출력은 JSON 문자열 배열 하나만. 설명 금지.

스타일 예시(말투·리듬만 참고. 이 예시의 사건·숫자·단어는 절대 쓰지 말 것):
원문 1문장 -> 가사 2줄
"1883년 8월 크라카타우 화산이 폭발해 소리가 4,800km 밖까지 들렸고 3만 6천 명이 숨졌습니다."
-> "1883년 8월, 섬이 터졌어"
-> "소리는 4,800킬로 밖까지 번졌어"
-> "3만 6천 명, 파도가 삼켰어"
(압운은 서로 다른 단어로 맞추고, 숫자는 한 줄에 하나, 줄은 짧게.)

원문:
{src}
"""

def make(a):
    from groq import Groq
    import generate_script as G
    db = G.load_db(); it = db[a.index]
    sents = split_sentences(it.get("narration", ""))
    if not sents: sys.exit("narration 이 없습니다")
    client = Groq(api_key=os.environ["GROQ_API_KEY"], timeout=90.0); models = G.pick_models(client)
    src = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(sents)); cands = []
    def parse(t):
        arr = G.extract_json(t)
        if not isinstance(arr, list): return None
        arr = [re.sub(r"^\d+[\.\)]\s*", "", str(x)).strip() for x in arr]
        arr = fix_numbers(sents, arr)
        hard, soft, ratio, badp = check(sents, arr); cands.append((hard, soft, ratio, badp, arr))
        return arr          # 일단 받아 두고 아래에서 판단
    def best():
        ok = [c for c in cands if not c[0]]
        return max(ok, key=lambda c: (c[2], not c[1])) if ok else None
    fb = ""
    for tries in range(4):
        prompt = PROMPT.format(n=len(sents), m=2 * len(sents), i2="(2i-1)", src=src) + (f"\n\n[이전 시도의 문제] {fb}\n위 문제를 고쳐 다시 작성하세요. 줄 수는 정확히 {2 * len(sents)}줄이고 연도·숫자는 원문 그대로입니다." if fb else "")
        G.ask_models(client, models, "당신은 사실에 충실한 한국어 랩 작사가입니다.", prompt, 1800, 2, parse)
        c = cands[-1] if cands else None
        if c and not c[0] and c[2] >= 0.8 and not c[1]: break
        fb = (c[0] or (f"라임 점수 {c[2]:.2f}: 줄 " + ", ".join(f"{a}-{b}" for a, b in c[3][:6]) + " 쌍의 끝 두 글자 모음을 같게 고치세요 (예: 쐈네/죽였네, 섬에서/점령해서)" + (f" / {c[1]}" if c[1] else ""))) if c else "JSON 배열 형식이 아님"
        print(f"  가사 시도 {tries + 1}/4: {fb[:90]}")
    pick = best()
    if pick and pick[2] < 0.8 and pick[3]:     # 마지막 수선: 안 맞는 쌍만 끝말을 고치게 한다
        rap0 = pick[4]
        for _ in range(2):
            lines = "\n".join(f"{i + 1}. {l}" for i, l in enumerate(rap0)); pairs = ", ".join(f"{a}-{b}" for a, b in pick[3])
            rp = (f"아래 랩 가사에서 {pairs}번 줄 쌍은 끝소리가 맞지 않습니다. 각 쌍의 두 줄이 같은 소리로 끝나도록(끝 두 글자의 모음 일치) 그 줄들의 끝말만 바꾸세요. "
                  f"사실·연도·숫자·줄 수({len(rap0)}줄)는 그대로. JSON 문자열 배열 하나만 출력.\n\n{lines}")
            G.ask_models(client, models, "당신은 한국어 랩 작사가입니다.", rp, 1800, 2, parse)
            nb = best()
            if nb and nb[2] > pick[2]: pick = nb; rap0 = nb[4]
            if pick[2] >= 0.8: break
    if not pick: sys.exit(f"랩 가사 생성 실패 ({fb})")
    rap = pick[4]; print(f"  가사 확정: 라임 점수 {pick[2]:.2f}" + (f" / 참고: {pick[1]}" if pick[1] else ""))
    new = {k: v for k, v in it.items() if k not in DROP}
    new.update(narration="\n".join(l if re.search(r"[.!?]$", l) else l + "." for l in rap), narration_original=it.get("narration", ""), status="scripted",
               rap=True, rap_of=a.index, title_line2="랩으로 듣는 이야기", review_ok=True)
    if len(rap) == 2 * len(sents):        # 문장당 2줄: 문장 번호로 적은 핵심 문구·이미지 배치를 줄 번호로 바꾼다
        if isinstance(new.get("highlights"), list):
            new["highlights"] = [{**h, "s": 2 * (int(h.get("s") or 1) - 1) + 1} for h in new["highlights"]]
        if isinstance(new.get("scene_img"), list):
            new["scene_img"] = [v for v in new["scene_img"] for _ in (0, 1)]
    db.append(new); G.save_db(db); n = len(db) - 1
    reuse_images(db, a.index, n)
    print(f"랩 소재 생성: {n} (원본 {a.index})\n")
    _k = len(rap) // len(sents) if sents else 1
    for gi, o in enumerate(sents): print(f"  {o[:40]}\n  🎤 " + "\n  🎤 ".join(rap[gi * _k:(gi + 1) * _k]) + "\n")
    print(f"다음: fetch_images.py --index {n} / generate_tts.py --index {n} (TTS_RATE=+8%) / build_video.py --index {n} / make_thumbnail --start {n} ... 영상 후 rap_short.py beat --index {n}")

CACHE_DIR = Path(__file__).resolve().parent / "img_cache"
def reuse_images(db, src, n):
    """원본의 장면 이미지(Cloudflare 한도를 쓴 것)를 복제 소재 폴더에 복사해 다시 받지 않게 한다. 원본 폴더가 없으면 img_cache/<원본번호>(이전 실행이 남긴 것)를 쓴다."""
    import shutil
    from common import visual_dir
    base = Path(__file__).resolve().parent
    dst = visual_dir(base, n, db[n]); sd = visual_dir(base, src, db[src])
    files = sorted(sd.glob("scene_*.png")) if sd.exists() else []
    if files:
        dst.mkdir(parents=True, exist_ok=True)
        for f in files: shutil.copy2(f, dst / f.name)
        got = len(files); where = sd
    else:
        import img_cache
        got = img_cache.restore_item(CACHE_DIR / str(src), dst) if (CACHE_DIR / str(src)).exists() else 0; where = CACHE_DIR / str(src)
    if got:
        if db[src].get("image_credits"): db[n]["image_credits"] = db[src]["image_credits"]
        try:    # 랩 가사로 장면 프롬프트가 달라져 'AI 이미지가 바뀐 장면'으로 보이면 복사한 이미지를 지우고 다시 만든다 -> 복사본의 기준 프롬프트를 지금 것으로 맞춰 둔다
            import ai_images
            cur = ai_images.make_prompts(db[n])
            db[n]["ai_prompts_done"] = list(cur)
            if db[src].get("image_queries_done") is not None: db[n]["image_queries_done"] = list(db[src]["image_queries_done"])
        except Exception as e:
            print(f"  (프롬프트 기준 맞춤 건너뜀: {type(e).__name__}: {e})")
        from generate_script import save_db; save_db(db)
        print(f"  장면 이미지 {got}장 재사용 ({where})"); return True
    print("  재사용할 장면 이미지가 없어 새로 받습니다"); return False

def _hz(m): return 440.0 * 2 ** ((m - 69) / 12.0)

# 스타일별 비트: kick/snare 위치(박 단위), hat(한 마디 16칸 중 칠 칸 → 세기), bass 근음(MIDI), chords(MIDI 3화음), 믹스 비율
STYLES = {
    "boombap": dict(kick=(0, 1.5, 2.5), snare=(1, 3), hat={k: (1.0 if k % 4 == 0 else (0.7 if k % 2 == 0 else 0.45)) for k in range(16)}, swing=0.012,
                    bass=[33, 33, 36, 31], chords=[(57, 60, 64), (57, 60, 64), (60, 64, 67), (55, 59, 62)], drum=1.0, pad=0.22, vinyl=1.0, bass_len=2.0, snd=dict(kick=(48,150,9,0.30),snare="snare",hat=(0.045,100,1.0),bass="sine",sat=1.0,lp=0,padw="fm",vib=0.0,verb=0.0)),
    "trap":    dict(kick=(0, 1.75, 2.5, 3.25), snare=(2,), hat={**{k: (0.9 if k % 2 == 0 else 0.4) for k in range(16)}, 13: 0.7, 14: 0.8, 15: 0.9}, swing=0.0,
                    bass=[29, 29, 32, 27], chords=[(53, 56, 60), (53, 56, 60), (56, 60, 63), (51, 55, 58)], drum=1.0, pad=0.16, vinyl=0.2, bass_len=1.0, snd=dict(kick=(42,90,14,0.18),snare="clap",hat=(0.03,160,1.6),bass="808",sat=2.5,lp=0,padw="soft",vib=0.0,verb=0.15)),
    "lofi":    dict(kick=(0, 2.5), snare=(1, 3), hat={k: 0.5 for k in range(0, 16, 2)}, swing=0.02,
                    bass=[36, 33, 38, 31], chords=[(60, 64, 67, 71), (57, 60, 64, 67), (62, 65, 69, 72), (55, 59, 62, 65)], drum=0.6, pad=0.42, vinyl=2.0, bass_len=2.0, snd=dict(kick=(52,60,10,0.32),snare="rim",hat=(0.06,70,0.5),bass="sine",sat=1.0,lp=2600,padw="fm",vib=0.004,verb=0.0)),
    "dark":    dict(kick=(0, 0.75, 2, 2.5), snare=(1, 3), hat={k: (0.9 if k % 4 == 0 else 0.35) for k in range(16)}, swing=0.0,
                    bass=[38, 34, 29, 36], chords=[(50, 53, 57), (46, 50, 53), (53, 57, 60), (48, 52, 55)], drum=1.0, pad=0.3, vinyl=0.5, bass_len=2.0, snd=dict(kick=(40,130,7,0.40),snare="snare",hat=(0.05,90,0.8),bass="saw",sat=3.0,lp=0,padw="saw",vib=0.0,verb=0.35)),
}
BGM_DIR = Path(__file__).resolve().parent / "bgm"
def bgm_files():
    return sorted(p for p in BGM_DIR.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg", ".flac")) if BGM_DIR.exists() else []
def pick_style(style, index):
    """'auto' 는 소재 번호로 고정해 고른다(같은 소재는 다시 만들어도 같은 비트). bgm/ 폴더에 음원이 있으면 후보에 포함."""
    names = list(STYLES) + [f"file:{p.name}" for p in bgm_files()]
    if style in (None, "", "auto"): return names[index % len(names)]
    return style

def beat_track(dur, sr, bpm, voice_rms, style="boombap"):
    import numpy as np
    if style.startswith("file:"):
        fp = BGM_DIR / style[5:]
        raw = subprocess.run(["ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", str(fp), "-t", f"{dur:.3f}", "-af", f"afade=t=in:d=0.5,afade=t=out:st={max(0, dur - 1.2):.2f}:d=1.2", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, dtype=np.float32); x = np.pad(x, (0, max(0, int(dur * sr) - len(x))))[:int(dur * sr)]
        return x * (voice_rms * 0.35 / (float(np.sqrt((x ** 2).mean())) or 1.0))
    P = STYLES.get(style) or STYLES["boombap"]; Z = P["snd"]
    n = int(dur * sr); t = np.arange(n) / sr; out = np.zeros(n, dtype=np.float32); bt = 60.0 / bpm; rnd = np.random.RandomState(7)

    def lowpass(x, fc):                       # 간단한 주파수 영역 저역통과 (scipy 없이)
        X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1.0 / sr)
        return np.fft.irfft(X / (1 + (f / fc) ** 2), len(x)).astype(np.float32)

    def add(at, wave, g=1.0):
        i = int(at * sr)
        if i < n: out[i:i + len(wave)] += wave[:n - i] * g
    f0, drop, dec, ln = Z["kick"]
    tk = np.arange(int(ln * sr)) / sr
    kick = (np.sin(2 * np.pi * (f0 + drop * np.exp(-tk * 30)) * tk) * np.exp(-tk * dec) * 1.3).astype(np.float32)
    if Z["snare"] == "clap":                  # 트랩: 짧은 노이즈 3번 겹친 클랩
        tc = np.arange(int(.18 * sr)) / sr; nz = rnd.randn(len(tc)); snare = np.zeros(len(tc), dtype=np.float32)
        for d0 in (0, .011, .022): i0 = int(d0 * sr); snare[i0:] += (nz[:len(tc) - i0] * np.exp(-tc[:len(tc) - i0] * 38)).astype(np.float32)
        snare = (np.diff(snare, prepend=0) * 1.6).astype(np.float32)
    elif Z["snare"] == "rim":                 # 로파이: 둔탁한 림샷
        tr = np.arange(int(.12 * sr)) / sr
        snare = lowpass((np.sin(2 * np.pi * 330 * tr) * 0.6 + rnd.randn(len(tr)) * 0.3) * np.exp(-tr * 45), 3500)
    else:
        ts = np.arange(int(.22 * sr)) / sr
        snare = ((rnd.randn(len(ts)) * 0.8 + np.sin(2 * np.pi * 185 * ts) * 0.5) * np.exp(-ts * 20)).astype(np.float32)
    hl, hd, hb = Z["hat"]
    th = np.arange(int(hl * sr)) / sr
    nz_ = rnd.randn(len(th)); nz_ = np.diff(nz_, prepend=0) * 0.6 if hb >= 1.5 else nz_      # 트랩은 차분으로 고역 강조(밝고 얇은 하이햇)
    hat = (nz_ * np.exp(-th * hd) * 0.4 * (1.0 if hb >= 1.5 else hb)).astype(np.float32)
    if Z["verb"]:                             # 스네어 뒤에 짧은 잔향
        pad_ = np.zeros(len(snare) + int(.25 * sr), dtype=np.float32); pad_[:len(snare)] = snare
        for dl, gn in ((.045, .6), (.09, .4), (.15, .25)): pad_[int(dl * sr):int(dl * sr) + len(snare)] += snare * gn * Z["verb"] * 2
        snare = pad_
    bars = int(dur / (4 * bt)) + 2
    for bar in range(bars):
        b0 = bar * 4 * bt
        for k in P["kick"]: add(b0 + k * bt, kick, P["drum"])
        for k in P["snare"]: add(b0 + k * bt, snare, P["drum"])
        for k, g in P["hat"].items(): add(b0 + k * bt / 4 + (P["swing"] if k % 2 else 0), hat, g * P["drum"])
        f = _hz(P["bass"][bar % 4]); m = (t >= b0) & (t < b0 + 4 * bt); tt = t[m] - b0
        if not m.any(): continue
        if Z["bass"] == "808":                # 길게 끄는 서브 + 시작에 피치 하강 + 포화
            ph = 2 * np.pi * (f * tt + 12 * (1 - np.exp(-tt * 18)) / 18 * 0 + 0.0)
            w = np.sin(2 * np.pi * f * tt + 6 * (1 - np.exp(-tt * 14))) * np.exp(-tt * 0.55)
        elif Z["bass"] == "saw":              # 다크: 거친 톱니파 베이스
            env0 = 0.6 + 0.4 * np.exp(-(tt % (P["bass_len"] * bt)) * 2.0)
            w = (2 * ((f * tt) % 1.0) - 1) * 0.7 * env0
            w = lowpass(w.astype(np.float32), 420)
        else:
            env0 = 0.55 + 0.45 * np.exp(-(tt % (P["bass_len"] * bt)) * 2.5)
            w = np.sin(2 * np.pi * f * tt) * env0
        out[m] += (np.tanh(w * Z["sat"]) / np.tanh(Z["sat"]) * 0.55).astype(np.float32)
    pad = np.zeros(n, dtype=np.float32)
    vib = 1 + Z["vib"] * np.sin(2 * np.pi * 0.6 * t)          # 로파이: 테이프 흔들림
    for bar in range(bars):
        b0 = bar * 4 * bt; m = (t >= b0) & (t < b0 + 4 * bt); tt = t[m] - b0; env = np.exp(-tt * 1.1) * 0.6 + 0.4
        if not m.any(): continue
        for mn in P["chords"][bar % 4]:
            f = _hz(mn) * vib[m]
            if Z["padw"] == "saw":
                w = ((2 * ((f * tt) % 1.0) - 1) + (2 * ((f * 1.007 * tt) % 1.0) - 1)) * 0.5
            elif Z["padw"] == "soft":
                w = np.sin(2 * np.pi * f * tt) * 0.8 + np.sin(2 * np.pi * f * 2 * tt) * 0.15
            else:
                w = np.sin(2 * np.pi * f * tt + 1.5 * np.sin(2 * np.pi * f * 2 * tt) * np.exp(-tt * 3))
            pad[m] += (w * env * 0.18).astype(np.float32)
    k = np.ones(int(sr * 0.0004) + 1) / (int(sr * 0.0004) + 1); pad = np.convolve(pad, k, "same").astype(np.float32)
    if Z["lp"]: pad = lowpass(pad, Z["lp"]); out = lowpass(out, Z["lp"] * 1.5)
    vinyl = (rnd.randn(n) * 0.02 * (rnd.rand(n) > 0.995)).astype(np.float32) * P["vinyl"]
    rms = float(np.sqrt((out ** 2).mean())) or 1.0
    out = out * (voice_rms * 0.55 / rms); prms = float(np.sqrt((pad ** 2).mean())) or 1.0
    return out + pad * (voice_rms * P["pad"] / prms) + vinyl * voice_rms

def tts_text(text):
    """문장 단위(line) 랩에서 TTS 로 읽힐 글: 'Yo'->'요', 'Yeah'->'예', 숫자는 한글로 풀어 또박또박(자막용 원문과는 따로 쓴다)."""
    def tok(w):
        core = re.sub(r"[^0-9A-Za-z가-힣%.,]", "", w)
        low = core.lower().strip(".,")
        if low == "yo": return w.replace(core, "요오" + re.sub(r"[^,.!?]", "", core))
        if low == "yeah": return w.replace(core, "예에" + re.sub(r"[^,.!?]", "", core))
        return spell_nums(w)
    return " ".join(tok(w) for w in str(text).split(" "))


def _est_words(text, start, end):
    """문장 안 단어(어절) 시작 시각을 글자 수 비례로 추정한다(문장 단위 랩에서도 한 단어씩 노랗게 박히는 자막을 쓰기 위해)."""
    toks = str(text).split()
    if not toks: return []
    w = [max(1, len(re.sub(r"[^가-힣A-Za-z]", "", spell_nums(t)))) for t in toks]
    tot = float(sum(w)); span = max(0.2, end - start); acc = 0.0; out = []
    for x in w: out.append({"start": round(start + span * acc / tot, 3)}); acc += x
    return out


def remap_sentences(orig_lines, sents):
    """엔진이 낸 문장 구간(sents: start/end/text)을, 가사 원문 줄 수(orig_lines)에 맞게 다시 나눈다. 글자 수(한글·영문·숫자) 위치로 시각을 선형 보간한다."""
    norm = lambda t: re.sub(r"[^0-9A-Za-z가-힣]", "", str(t))
    L = [max(1, len(norm(tts_text(l)))) for l in orig_lines]; tot = float(sum(L))
    T = [max(1, len(norm(x.get("text", "")))) for x in sents]; ttot = float(sum(T))
    ranges, acc = [], 0.0
    for x, t in zip(sents, T): ranges.append((acc / ttot, (acc + t) / ttot, float(x["start"]), float(x["end"]))); acc += t
    def at(p):
        for a_, b_, s0, e0 in ranges:
            if p <= b_ + 1e-9: return s0 + (e0 - s0) * (0 if b_ == a_ else (p - a_) / (b_ - a_))
        return ranges[-1][3]
    out, c = [], 0.0
    for l, n in zip(orig_lines, L):
        out.append({"start": round(at(c / tot), 3), "end": round(at((c + n) / tot), 3), "text": l}); c += n
    return out

def align(a):
    """각 가사 줄을 비트 격자(2박 단위)에 맞게 늘이고/줄이고 줄 사이에 비트용 여백을 둬서 박자에 올라타게 한다. 음성 파일과 timing json 을 덮어쓴다(원본은 _orig 로 보관)."""
    import numpy as np, shutil
    import generate_script as G
    db = G.load_db(); it = db[a.index]; ap = Path(it["audio_path_v2"]); tp = Path(it["timing_path_v2"]); sr = 44100; U = 2 * 60.0 / a.bpm
    if not ap.exists(): sys.exit(f"음성 파일 없음: {ap}")
    bk = ap.with_name(ap.stem + "_orig" + ap.suffix); tbk = tp.with_name(tp.stem + "_orig.json")
    src = bk if bk.exists() else ap; tsrc = tbk if tbk.exists() else tp      # 다시 돌려도 원본 기준
    if not bk.exists(): shutil.copy(ap, bk)
    if not tbk.exists(): shutil.copy(tp, tbk)
    data = json.load(open(tsrc, encoding="utf-8")); chunks = []; new = []; pos = 0.0
    _orig_lines = split_sentences(it.get("narration", ""))
    if len(_orig_lines) != len(data["sentences"]):               # 엔진이 문장을 다르게 쪼갠 경우: 글자 위치로 가사 원문 줄에 시간을 다시 나눠 붙인다
        data["sentences"] = remap_sentences(_orig_lines, data["sentences"])
    for _i, s_ in enumerate(data["sentences"]):
        s_ = {**s_, "text": _orig_lines[_i]}                    # TTS 용으로 풀어 쓴 글(요/한글 숫자)이 아니라 가사 원문을 자막으로
        st, en = float(s_["start"]), float(s_["end"]); d = max(0.3, en - st)
        u = max(1, round(d / U)); r = d / (u * U * 0.94)
        while r > 1.45: u += 1; r = d / (u * U * 0.94)
        while r < 0.80 and u > 1: u -= 1; r = d / (u * U * 0.94)
        r = min(max(r, 0.75), 1.6); T = u * U
        af = f"atempo={r:.4f},acompressor=threshold=-18dB:ratio=3:attack=5:release=60,aecho=0.8:0.5:90:0.18,apad=whole_dur={T:.4f}"
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{st:.3f}", "-t", f"{d:.3f}", "-i", str(src), "-af", af, "-t", f"{T:.4f}", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                             capture_output=True, check=True).stdout
        x = np.frombuffer(raw, dtype=np.float32); need = int(round(T * sr)); x = np.pad(x, (0, max(0, need - len(x))))[:need]; chunks.append(x)
        _e = round(pos + min(T, d / r), 3)
        new.append({"start": round(pos, 3), "end": _e, "text": s_["text"], "words": _est_words(s_["text"], pos, _e)}); pos += T
    y = np.concatenate(chunks); y = y / max(1.0, float(np.abs(y).max()) / 0.95)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-b:a", "192k", str(ap)], input=y.astype(np.float32).tobytes(), check=True)
    data["sentences"] = new; data["rap_bpm"] = a.bpm; json.dump(data, open(tp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"박자 맞춤({a.bpm}bpm, 2박={U:.2f}초 단위): {len(new)}줄, 총 {pos:.1f}초)")



_D = "영일이삼사오육칠팔구"; _U = ["", "십", "백", "천"]; _BIG = ["", "만", "억", "조"]
def _sino4(n):
    out = ""
    for i, d in enumerate(reversed(str(n))):
        d = int(d)
        if d: out = ("" if (d == 1 and i > 0) else _D[d]) + _U[i] + out
    return out
def sino(n):
    if n == 0: return "영"
    parts, i = [], 0
    while n: n, r = divmod(n, 10000); parts.append((_sino4(r) + _BIG[i]) if r else ""); i += 1
    return "".join(reversed(parts))
NATIVE = {1: "한", 2: "두", 3: "세", 4: "네"}
_ON = ["", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉"]
_TEN = ["", "열", "스물", "서른", "마흔", "쉰", "예순", "일흔", "여든", "아흔"]
COUNTERS = ("명", "마리", "개", "잔", "병", "그루", "채", "척", "살", "송이", "번", "곳", "시", "권", "장", "가지")
def native(n):
    """1~99 고유어 수: 43 -> '마흔세', 20 -> '스무', 21 -> '스물한' (명·마리·개 등 세는 말 앞에서 쓴다)"""
    t, o = divmod(n, 10)
    return "스무" if (t == 2 and o == 0) else _TEN[t] + _ON[o]
_UNITS = [(r"km\s*(?:\^\s*2|²)|㎢", "제곱킬로미터"), (r"m\s*(?:\^\s*2|²)|㎡", "제곱미터"), (r"km\s*/\s*h|㎞/h", "킬로미터 퍼 아워"),
          (r"(?:km|㎞)", "킬로미터"), (r"cm", "센티미터"), (r"mm", "밀리미터"), (r"kg", "킬로그램"), (r"mg", "밀리그램"),
          (r"ha", "헥타르"), (r"°\s*C|℃", "도"), (r"m", "미터"), (r"g", "그램"), (r"[lL]", "리터"), (r"t", "톤")]
def spell_units(w):
    """'5,000km²' -> '5,000제곱킬로미터', 'km^2' -> '제곱킬로미터', '300m' -> '300미터', 'kg' -> '킬로그램' (영어 단위가 안 읽히는 문제). 영어 단어 안의 글자는 건드리지 않는다."""
    for pat, ko in _UNITS:
        w = re.sub(r"(?<![A-Za-z])(?:" + pat + r")(?![A-Za-z])", ko, w)
    return w

def spell_nums(w):
    w = spell_units(w)
    """'64명' -> '육십사명', '3마리' -> '세마리', '1859년' -> '천팔백오십구년', '12.5%' -> '십이점오퍼센트'. 숫자를 또박또박 읽게 한글로 풀어 쓴다."""
    def rep(m):
        txt, unit = m.group(1).replace(",", ""), m.group(2)
        if "." in txt:
            a, b = txt.split("."); return sino(int(a or 0)) + "점" + "".join(_D[int(c)] for c in b) + unit
        n = int(txt)
        if unit.startswith(COUNTERS) and not unit.startswith(("곳곳", "장군", "장면", "채널", "개최", "개발", "개방", "개혁", "번역", "번영")) and 1 <= n <= 99:
            return native(n) + " " + unit            # '43명' -> '마흔세 명' (고유어 + 띄어서: TTS가 단위를 삼키지 않게)
        if unit.startswith(("명", "마리", "개", "척", "채", "그루", "송이", "곳")): return sino(n) + " " + unit   # 100 이상은 '백 명'
        if unit.startswith("월") and n in (6, 10): return {6: "유", 10: "시"}[n] + unit                         # 유월·시월 (육월·십월 아님)
        if unit.startswith(("년", "월", "일", "세기", "시", "초", "분", "주", "세")) and not unit.startswith(("일본", "시대", "시민", "시장", "시절", "시작", "일부", "일반", "일부", "초기", "초반", "주민", "주변", "세계", "세력", "세금")):
            return sino(n) + " " + unit              # '2010년' -> '이천십 년': 끝의 'ㄴ' 받침 단위가 뭉개져 잘리지 않게 띄어서 또렷하게
        return sino(n) + unit
    return re.sub(r"(\d[\d,]*\.?\d*)([가-힣%]*)", lambda m: rep(m).replace("%", "퍼센트"), w)

_USED = {}

def _edge_word(word, out_wav, pitch=0, vol=0, rate=0):
    import os, asyncio, edge_tts
    mp3 = str(out_wav) + ".mp3"
    voice = os.environ.get("TTS_EDGE_VOICE") or "ko-KR-InJoonNeural"
    asyncio.run(edge_tts.Communicate(word, voice, rate=f"{rate:+d}%", volume=f"{vol:+d}%", pitch=f"{pitch:+d}Hz").save(mp3))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", mp3, str(out_wav)], check=True); os.unlink(mp3)

def ACCENT(i, n, is_num):
    """Edge 전용 강약·고저·길이: (피치 Hz, 음량 %, 속도 %). 줄 끝(라임) 단어는 높고 크고 길게, 숫자는 강조, 줄 첫 단어는 살짝 세게, 중간은 평평. 환경변수 RAP_ACCENT=0 으로 끔."""
    import os
    if os.environ.get("RAP_ACCENT", "1") == "0": return (0, 0, 0)
    if i == n - 1: return (14, 25, -12)
    if is_num: return (8, 15, -6)
    if i == 0: return (4, 10, 0)
    return (0, 0, 0)

def synth_word(word, out_wav, pitch=0, vol=0, rate=0):
    """단어 하나를 음성으로. RAP_TTS=edge 면 Edge(피치 조절 가능: 줄 끝 라임 단어·숫자를 높여 억양을 준다), 기본은 Supertonic(키 불필요) 우선, 안 되면 Edge."""
    import os
    if os.environ.get("RAP_TTS", "").lower() == "edge":
        try:
            _edge_word(word, out_wav, pitch, vol, rate); _USED["edge"] = _USED.get("edge", 0) + 1; return
        except Exception as e0:
            _USED["fallback"] = _USED.get("fallback", 0) + 1
            if _USED["fallback"] == 1: print(f"  ⚠ Edge 실패({type(e0).__name__}: {str(e0)[:80]}) -> Supertonic로 대체")
    try:
        from tts_fallback import supertonic_sentence
        supertonic_sentence(word, out_wav, "ko", 1.0); _USED["supertonic"] = _USED.get("supertonic", 0) + 1; return
    except Exception as e1:
        try:
            _edge_word(word, out_wav, pitch, vol, rate); _USED["edge"] = _USED.get("edge", 0) + 1; return
        except Exception as e2:
            raise RuntimeError(f"단어 음성 실패: {word} / {str(e1)[:60]} / {str(e2)[:60]}")

def _atempo(r):
    f = []
    while r > 2.0: f.append("atempo=2.0"); r /= 2.0
    while r < 0.5: f.append("atempo=0.5"); r /= 0.5
    f.append(f"atempo={r:.4f}"); return ",".join(f)

def _line_style(i, n, line):
    """섞기 모드: 이 줄을 문장 흐름으로 읽을지. 숫자·단위가 있는 줄(정확한 발음·강조)과 첫 줄·마지막 줄(펀치라인)은 단어별, 나머지는 번갈아."""
    if re.search(r"\d", line) or i == 0 or i == n - 1: return False
    return i % 2 == 1

def _fx_line(buf, sr, bt, hook, nm):
    """RAP_FX=on: 후크 줄은 더블링(1.5% 다른 속도로 한 번 더 깔기)+박자 절반 에코, 벌스 줄은 약한 에코. 마지막에 낮은 추임새는 flow()에서 넣는다."""
    import numpy as np, subprocess
    def ff(x, af):
        return np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-af", af, "-f", "f32le", "-"],
                                            input=x.astype(np.float32).tobytes(), capture_output=True, check=True).stdout, dtype=np.float32).copy()
    n = len(buf); out = buf.copy()
    if hook:
        d = ff(buf, "atempo=1.015,highpass=f=180")
        out[:min(n, len(d))] += 0.42 * d[:n]
        e = ff(out, f"aecho=0.8:0.5:{int(bt * 500)}:0.28")
    else:
        e = ff(out, f"aecho=0.85:0.4:{int(bt * 500)}:0.14")
    e = e[:n] if len(e) >= n else np.pad(e, (0, n - len(e)))
    return e


def flow(a):
    """단어(어절)별로 따로 읽은 음성을 16분음표 격자 위에 하나씩 얹어 끊어 읽는 랩 플로우를 만든다. 음성 파일과 timing json 을 덮어쓴다."""
    import numpy as np, shutil
    import generate_script as G
    db = G.load_db(); it = db[a.index]; sr = 44100; bt = 60.0 / a.bpm; S = bt / 4; bar = 4 * bt
    lines = split_sentences(it.get("narration", ""))
    ap = Path(it.get("audio_path_v2") or (Path("audio") / f"{a.index:04d}_rap_v2.mp3")); tp = Path(it.get("timing_path_v2") or ap.with_name(ap.stem + "_timing.json"))
    ap.parent.mkdir(parents=True, exist_ok=True); work = ap.parent / f"_rapflow_{a.index}"; shutil.rmtree(work, ignore_errors=True); work.mkdir()
    cache, out_lines, timing, pos = {}, [], [], 0.0
    import os as _os; _USED.clear()
    print(f"음성 설정: 엔진={_os.environ.get('RAP_TTS') or 'supertonic'} · Supertonic 목소리={_os.environ.get('SUPERTONIC_VOICE_KO') or '기본'} · Edge 목소리={_os.environ.get('TTS_EDGE_VOICE') or '기본'}")
    def word_audio(w, acc=(0, 0, 0)):
        _vk = _os.environ.get("SUPERTONIC_VOICE_KO") or ""
        if (w, acc, _vk) in cache: return cache[(w, acc, _vk)]
        raw = work / f"w{len(cache):03d}.wav"; synth_word(w, raw, *acc)
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(raw), "-af", "silenceremove=start_periods=1:start_threshold=-48dB,areverse,silenceremove=start_periods=1:start_threshold=-62dB,areverse,apad=pad_dur=0.05,aresample=%d" % sr,
                              "-ac", "1", "-f", "f32le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(pcm, dtype=np.float32).copy()
        if len(x) < 0.09 * sr: print(f"  ⚠ 단어 음성이 거의 비었음(무음 처리됨): {w!r} {len(x)/sr:.2f}초")
        cache[(w, acc, _vk)] = x; return x
    _fx = _os.environ.get("RAP_FX", "").lower() in ("on", "1", "true")
    if _fx: print("보컬 처리(RAP_FX): 박자 흔들기·후크 더블링·에코·추임새")
    mix = bool(getattr(a, "mix", False))
    if mix: print("랩 방식: 섞기(숫자 있는 줄·첫 줄·끝 줄은 단어별, 나머지는 한 줄씩 문장 흐름으로 번갈아)")
    _duet = [v.strip() for v in (_os.environ.get("RAP_DUET") or "").split(",") if v.strip()]
    if len(_duet) >= 2: print(f"혼성 랩: 줄마다 {_duet[0]}(남) / {_duet[1]}(여) 번갈아")
    for li, line in enumerate(lines):
        _rv_ = it.get("rap_voices")
        if isinstance(_rv_, list) and li < len(_rv_) and _rv_[li]: _os.environ["SUPERTONIC_VOICE_KO"] = str(_rv_[li])      # 줄마다 지정한 목소리(후크=여성, 벌스=남성)
        elif len(_duet) >= 2: _os.environ["SUPERTONIC_VOICE_KO"] = _duet[li % 2]
        if mix and _line_style(li, len(lines), line):            # 문장 흐름 줄: 문장 전체를 한 번에 읽혀 자연스럽게, 마디에 맞춰 속도만 조절
            x = word_audio(tts_text(line)); nat = len(x) / sr
            k = min((1, 2, 3), key=lambda k: abs(np.log(max(nat, 0.5) / (k * bar * 0.9))))
            while k < 4 and nat / (k * bar * 0.93) > 1.3: k += 1
            span = k * bar * 0.93; r = min(max(nat / span, 0.85), 1.5)
            y = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-af", _atempo(r), "-f", "f32le", "-"],
                                             input=x.tobytes(), capture_output=True, check=True).stdout, dtype=np.float32).copy()
            y = y[:int(span * sr)]; buf = np.zeros(int(k * bar * sr) + sr, dtype=np.float32); buf[:len(y)] += y * 1.1
            e_ = round(pos + min(span, len(y) / sr), 3)
            out_lines.append(buf[:int(k * bar * sr)]); timing.append({"start": round(pos, 3), "end": e_, "text": line, "words": _est_words(line, pos, e_)}); pos += k * bar
            continue
        words = [re.sub(r"[,!?.…~\"'“”]+", "", w) for w in line.split()]; words = [("요오" if w.lower() == "yo" else ("예에" if w.lower() == "yeah" else w)) for w in words if w]
        isnum = [bool(re.search(r"\d", w)) for w in words]
        xs = [word_audio(spell_nums(w), ACCENT(i, len(words), isnum[i])) for i, w in enumerate(words)]; d = [max(0.12, len(x) / sr) * (1.35 if n else 1.0) for x, n in zip(xs, isnum)]; nat = sum(d)      # 숫자는 칸을 더 넓게 (Edge 일 때는 줄 끝·숫자에 피치/음량/속도 강약 적용)
        k = min((1, 2, 3), key=lambda k: abs(np.log(max(nat, 0.5) / (k * bar * 0.9))))        # 한 줄이 몇 마디(bar)를 쓸지: 말 속도가 가장 덜 변하는 쪽
        while k < 4 and nat / (k * bar * 0.93) > 1.25: k += 1                                 # 평균 25% 넘게 빨라져야 하면 한 마디 더 줘서 음절이 뭉개지지 않게
        span = k * bar * 0.93; f = span / nat; cum, ons = 0.0, []
        for di in d: ons.append(cum); cum += di * f
        sn = []                                                                              # 16분음표 격자에 붙이되 순서와 최소 간격 유지
        for o in ons:
            g = int(round(o / S)); g = max(g, (sn[-1] + 1) if sn else 0); sn.append(g)
        ends = [sn[i + 1] if i + 1 < len(sn) else int(round(span / S)) for i in range(len(sn))]
        buf = np.zeros(int(k * bar * sr) + sr, dtype=np.float32); wstarts = [round(pos + g * S, 3) for g in sn]
        for x, g0, g1, w, isn in zip(xs, sn, ends, words, isnum):
            slot = max(S, (g1 - g0) * S - 0.012); dn = len(x) / sr; r = min(max(dn / slot, 0.85), 1.25 if isn else 1.7)     # 최대 1.7배속: 그 이상 줄이면 끝음절이 뭉개지므로 다음 칸에 살짝 걸치게 둔다
            y = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-af", _atempo(r), "-f", "f32le", "-"],
                                             input=x.tobytes(), capture_output=True, check=True).stdout, dtype=np.float32).copy()
            keep = int((slot + (1.0 if isn else 0.45) * S) * sr)                                                     # 다음 단어 시작 직전까지만 (칸의 45% 정도는 걸쳐도 됨)
            if len(y) > keep:                                                                       # 잘라야 할 때는 뚝 끊지 않고 짧게 페이드
                y = y[:keep]; nf = int(0.03 * sr); y[-nf:] *= np.linspace(1, 0, nf, dtype=np.float32)
            y = y * (1.25 if g0 % 4 == 0 else 1.0) * (1.3 if isn else 1.0)                                                 # 박(1,2,3,4박) 머리의 단어는 조금 세게
            i0 = int(g0 * S * sr)
            if _fx:                                  # 사람처럼 박자 앞뒤로 살짝 흔들기(±18ms), 줄 끝 단어는 조금 더 늦게 눕힘
                i0 = max(0, i0 + int(((sum(map(ord, w)) + g0) % 7 - 3) * 0.006 * sr) + (int(0.02 * sr) if w is words[-1] else 0))
            buf[i0:i0 + len(y)] += y[:max(0, len(buf) - i0)]
        if _fx:
            _hook = isinstance(_rv_, list) and li < len(_rv_) and str(_rv_[li] or "").upper().startswith("F")
            buf = _fx_line(buf, sr, bt, _hook, len(buf))
            if _hook:                                # 후크 줄 끝에 낮은 추임새
                try:
                    _ad = word_audio("예"); _p = int(max(0, k * bar * 0.93 - len(_ad) / sr * 0.9) * sr)
                    buf[_p:_p + len(_ad)] += 0.35 * _ad[:max(0, len(buf) - _p)]
                except Exception as _e:
                    print("  추임새 건너뜀:", str(_e)[:60])
        out_lines.append(buf[:int(k * bar * sr)]); toks = line.split(); timing.append({"start": round(pos, 3), "end": round(pos + span, 3), "text": line, **({"words": [{"start": t0} for t0 in wstarts]} if len(toks) == len(wstarts) else {})}); pos += k * bar
    y = np.concatenate(out_lines); y = y / max(1.0, float(np.abs(y).max()) / 0.92)
    y = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-af", "acompressor=threshold=-20dB:ratio=3:attack=4:release=50,aecho=0.8:0.5:80:0.15", "-f", "f32le", "-"],
                                     input=y.astype(np.float32).tobytes(), capture_output=True, check=True).stdout, dtype=np.float32)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-b:a", "192k", str(ap)], input=y.tobytes(), check=True)
    json.dump({"voice": "supertonic-rapflow", "rate": "+0%", "volume": "+0%", "pitch": "+0Hz", "sentences": timing, "rap_bpm": a.bpm}, open(tp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    it["audio_path_v2"] = str(ap); it["timing_path_v2"] = str(tp); it["status_tts_v2"] = "done"; it["tts_voice_v2"] = "supertonic-rapflow"; G.save_db(db)
    shutil.rmtree(work, ignore_errors=True); print(f"랩 플로우 음성 완료({a.bpm}bpm): {len(lines)}줄, 총 {pos:.1f}초, 단어 {len(cache)}종\n실제 사용 엔진(단어 수): {dict(_USED)}")

def fill_gaps(a):
    """이미지를 못 받은 장면(한도 초과·너무 작은 사진 등)을 가장 가까운 장면 이미지로 채운다. 색 카드로 영상을 만들지 않으면서 build_video의 '이미지 누락' 중단을 막는다."""
    import shutil
    import generate_script as G
    from common import visual_dir
    from scenes import used_scene_count
    db = G.load_db(); it = db[a.index]; base = Path(__file__).resolve().parent
    fol = visual_dir(base, a.index, it); n = used_scene_count(it)
    have = [k for k in range(1, n + 1) if (fol / f"scene_{k:02d}.png").exists()]
    if not have: sys.exit("받은 이미지가 하나도 없습니다")
    fixed = []
    for k in range(1, n + 1):
        p = fol / f"scene_{k:02d}.png"
        if p.exists(): continue
        near = min(have, key=lambda h: (abs(h - k), h > k))      # 가까운 장면, 같은 거리면 앞 장면
        shutil.copy2(fol / f"scene_{near:02d}.png", p); fixed.append((k, near))
    print("빈 장면 채움: " + (", ".join(f"{k}번<-{n_}번" for k, n_ in fixed) if fixed else "없음"))

def beat(a):
    import numpy as np
    import generate_script as G
    db = G.load_db(); it = db[a.index]; vp = it.get("video_path_v6")
    if vp and str(vp).endswith("_rap.mp4") and it.get("video_path_beatless") and Path(it["video_path_beatless"]).exists():
        vp = it["video_path_beatless"]       # 이미 비트가 입혀진 영상 위에 또 입히지 않는다(스타일을 바꿔 다시 입힐 때)
    if not vp or not Path(vp).exists(): sys.exit(f"영상 파일이 없습니다: {vp}")
    sr = 44100
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", vp, "-vn", "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    v = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2); dur = len(v) / sr; rms = float(np.sqrt((v ** 2).mean())) or 0.1
    sty = pick_style(getattr(a, "style", "auto"), a.index); print(f"비트 스타일: {sty}")
    b = _fit(beat_track(dur, sr, a.bpm, rms, sty), len(v))[:, None]; mix = np.clip(v + b, -1, 1).astype(np.float32)
    out = str(Path(vp).with_name(Path(vp).stem + "_rap.mp4"))
    with tempfile.NamedTemporaryFile(suffix=".raw", delete=False) as f: f.write(mix.tobytes()); tmp = f.name
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", vp, "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", tmp, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", out], check=True)
    os.unlink(tmp)
    try:
        import loudness; loudness.normalize(out)      # 비트 입힌 뒤 최종 음량을 -14 LUFS 로
    except Exception as _e: print(f"  (음량 맞춤 건너뜀: {_e})")
    it["video_path_beatless"] = vp; it["video_path_v6"] = out; G.save_db(db); print(f"비트 입힘({sty}, {a.bpm}bpm): {out}")

def _fit(b, n):
    """비트 길이를 음성 샘플 수(n)에 정확히 맞춘다 (int(dur*sr) 반올림 오차 1샘플 방지)."""
    import numpy as np
    return np.pad(b, (0, max(0, n - len(b))))[:n]

def preview(a):
    """영상 없이 랩 음성(+비트)만 mp3 로 만들어 미리 듣는다. 비트 스타일/BPM 비교용."""
    import numpy as np
    import generate_script as G
    db = G.load_db(); it = db[a.index]; ap = it.get("audio_path_v2")
    if not ap or not Path(ap).exists(): sys.exit("랩 음성이 없습니다. 먼저 '음성 만들기'를 하세요")
    sr = 44100
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", ap, "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    v = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2); dur = len(v) / sr; rms = float(np.sqrt((v ** 2).mean())) or 0.1
    sty = pick_style(getattr(a, "style", "auto"), a.index)
    out = Path(ap).with_name(f"{Path(ap).stem}_preview_{sty.replace(':', '_')}.mp3")
    mix = v if sty == "none" else np.clip(v + _fit(beat_track(dur, sr, a.bpm, rms, sty), len(v))[:, None], -1, 1).astype(np.float32)
    with tempfile.NamedTemporaryFile(suffix=".raw", delete=False) as f: f.write(mix.tobytes()); tmp = f.name
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", tmp, "-b:a", "192k", str(out)], check=True); os.unlink(tmp)
    print(f"미리듣기 파일({sty}, {a.bpm}bpm): {out}")

def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    m = sp.add_parser("make"); m.add_argument("--index", type=int, required=True)
    fl = sp.add_parser("flow"); fl.add_argument("--index", type=int, required=True); fl.add_argument("--bpm", type=int, default=92); fl.add_argument("--mix", action="store_true")
    al = sp.add_parser("align"); al.add_argument("--index", type=int, required=True); al.add_argument("--bpm", type=int, default=92)
    b = sp.add_parser("beat"); b.add_argument("--index", type=int, required=True); b.add_argument("--bpm", type=int, default=92); b.add_argument("--style", default="auto", help="auto|boombap|trap|lofi|dark|file:<bgm폴더 파일명>")
    pv = sp.add_parser("preview"); pv.add_argument("--index", type=int, required=True); pv.add_argument("--bpm", type=int, default=92); pv.add_argument("--style", default="auto")
    g = sp.add_parser("fill-gaps"); g.add_argument("--index", type=int, required=True)
    a = ap.parse_args(); {"make": make, "flow": flow, "align": align, "beat": beat, "fill-gaps": fill_gaps, "preview": preview}[a.cmd](a)
if __name__ == "__main__":
    main()
