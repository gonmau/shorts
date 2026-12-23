# -*- coding: utf-8 -*-
"""시청자 심리 기반 스토리 설계 규칙 (쇼츠·롱폼 공통).

대본은 '사실 나열'이 아니라 '질문 하나를 던지고 끝에서 답하는 이야기'여야 끝까지 본다.
- short_block()      : 쇼츠 대본 프롬프트에 붙이는 규칙
- longform_block(..) : 롱폼 섹션/오프닝/엔딩 프롬프트에 붙이는 규칙
- check_longform(..) : 직접 쓴/생성한 롱폼 대본의 구조 점검 -> [(위치, 문제)]
- 실행: python story_craft.py deep <소스번호>   (deep_db.json 의 심층편 점검)

근거가 되는 원리 (요약)
 1) 호기심 간극: 아는 것과 알고 싶은 것 사이의 틈이 보일 때 계속 본다. 답을 먼저 다 주면 떠난다.
 2) 약속과 회수: 제목·오프닝이 건 약속(질문)을 엔딩이 풀어야 '잘 봤다'가 된다.
 3) 놀람 = 예상 + 위반: 먼저 '보통 이렇게 생각한다'를 깔아야 반전이 놀라움이 된다.
 4) 동기 먼저(왜): 사건 나열보다 '왜 그랬나 -> 무슨 일이 -> 결과 -> 그래서 지금'이 기억에 남는다.
 5) 구체성: 숫자는 시청자 크기로 환산(히로시마의 260배), 추상어 대신 장면·사람·물건.
 6) 감정 곡선과 피크엔드: 장마다 감정 목표(궁금→경악→긴장→안도/먹먹)를 두고 마지막을 가장 크게, 여운으로 끝낸다.
 7) 연결의 이유: 장 사이는 '앞 장의 결과 -> 새 긴장 -> 다음 소재가 같은 영상인 이유' 세 가지를 담는다.
"""
import json
import re
import sys
from pathlib import Path

PRINCIPLES = """[이야기 설계 원칙 — 시청자 심리 기반. 사실 나열이 되면 실패입니다]
1. 중심 질문 하나: 영상 전체가 답하는 질문(예: '핵무기를 막은 것은 무엇이었나')을 먼저 정하고, 모든 소주제는 그 질문의 서로 다른 단계나 답이어야 합니다. 질문과 상관없는 사실은 아무리 흥미로워도 뺍니다.
2. 약속과 회수: 제목과 오프닝이 약속한 것을 엔딩에서 반드시 풀어 줍니다. 오프닝의 핵심 단어(장면·숫자)를 엔딩에서 다시 꺼내 '아, 그래서'가 되게 합니다.
3. 호기심 간극: 답을 앞에서 다 말하지 않습니다. 문장마다 '그래서 어떻게 됐지?'가 남게 하고, 장 끝에는 열린 고리(결과 직전, 이상한 사실, 질문)를 남겨 다음 장에서 풉니다.
4. 놀람은 '예상 + 위반': 먼저 사람들이 보통 생각하는 것을 한 문장으로 깔고, 그다음 사실로 깨뜨립니다. (예: '안전장치가 네 겹이었습니다. 그런데 세 겹이 한꺼번에 풀렸습니다.')
5. 동기부터(왜): 각 사건은 '왜 그런 걸 만들었나/했나(동기·두려움) -> 무슨 일이 벌어졌나 -> 결과 -> 지금은 어떤가' 순서로 풀어 줍니다. 연표 나열('1957년… 1961년… 1964년…') 금지. 연도는 장면에 필요할 때만.
6. 구체성: 추상어 대신 장면·사람·물건으로 말하고, 큰 숫자는 시청자가 아는 크기로 환산합니다(근거에 있는 비교만).
7. 감정 목표: 장마다 느끼게 할 감정을 하나 정합니다(궁금→경악→긴장→허탈→먹먹→안도). 감정 단어를 직접 말하지 말고 장면으로 전달합니다.
8. 장 연결 3요소: (앞 장의 결과 한 줄) → (그래서 생긴 새 긴장·질문) → (다음 소재가 같은 영상에 있는 이유). '다음은 ~입니다'만 말하는 연결은 실패입니다. 앞 장에 없던 주제를 갑자기 '그러나'로 시작하지 않습니다.
9. 오프닝(15~30초): ① 가장 센 장면 한 컷 ② 이 영상이 다루는 것(대상·개수·관점) ③ 끝까지 보면 얻는 것(중심 질문). 목차 낭독이나 나라 이름 소개로 끝내지 않습니다.
10. 피크엔드: 가장 큰 장면을 마지막 장에 두고, 엔딩은 중심 질문에 답한 뒤 짧은 여운 한 문장으로 끝냅니다. 구독·좋아요 요청 금지.
11. 정확성: 자료에 없는 숫자·사실은 만들지 않습니다. 근거가 갈리는 주장은 단정하지 않습니다."""

SHORT_RULES = """[쇼츠 이야기 설계 — 짧을수록 질문은 하나, 반전은 하나]
- 첫 문장은 질문이 아니라 사건 단정문으로, 숫자·연도·규모 중 하나를 넣습니다(예: "1999년 9월 23일, 화성 궤도에 들어가던 탐사선이 교신이 끊긴 채 사라졌습니다"). 규칙·풍습 설명이나 "~일까요?"로 시작하지 않습니다.
- 첫 문장에서 '이상한 상황'을 던져 궁금증을 열고, 중반 '그런데'에서 예상을 뒤집고, 마지막은 그 질문의 답과 여운 한 문장으로 닫습니다.
- 동기(왜 그랬나)를 한 문장은 꼭 넣습니다. 사건만 나열하면 '그래서?'가 남습니다.
- 큰 숫자는 시청자가 아는 크기로 환산하는 한 문장(근거에 있는 비교만)을 하나 넣으면 기억에 남습니다.
- 감정은 직접 말하지 말고(소름·놀랍게도 금지) 장면과 숫자로 느끼게 합니다."""


def short_block():
    return "\n\n" + SHORT_RULES


def longform_block(kind="section"):
    """kind: section | intro | outro"""
    extra = {
        "section": "\n[이 섹션] 동기(왜) → 사건 → 결과 → 의미 순서. 첫 문장은 앞 장의 결과를 받아 새 긴장을 만들고, 마지막 문장은 열린 고리나 다음 장으로 이어지는 이유로 끝냅니다.",
        "intro": "\n[오프닝] 가장 센 장면 → 이 영상이 다루는 것(대상·개수·관점) → 끝까지 보면 알게 되는 것(중심 질문). 제목과 같은 핵심 단어를 쓰고, 나라·목차 나열로 끝내지 않습니다.",
        "outro": "\n[엔딩] 중심 질문에 직접 답하고, 오프닝의 장면·숫자를 다시 꺼내 회수한 뒤, 여운 한 문장으로 끝냅니다.",
    }.get(kind, "")
    return "\n\n" + PRINCIPLES + extra


# ------------------------------------------------------------------ 점검
_LINK = re.compile(r"(그런데|그러나|하지만|문제는|그렇다면|이번에는|반대로|한편|같은 시기|그 뒤|몇 년 뒤|그래서|이 때문에|그 결과|거기서|이처럼|그리고|그 \d+년 뒤|\d+년 뒤|실제로|땅 위|하늘에서|그런 경보)")
_WHY = re.compile(r"(때문|위해|이유|목적|노렸|필요|두려|막으려|대비|맞서|해결|까닭|그래서|걱정|겨냥|불안)")
_OPEN = re.compile(r"(\?|까요|그런데|문제는|그러나|하지만|아직|남아|다음|이어|그날|바로|그때|어떻게|이번에는)")
_YEARSENT = re.compile(r"^\s*(\d{3,4}년|\d{1,2}월 \d{1,2}일)")


def _sents(t):
    return [x.strip() for x in re.split(r"(?<=[.!?。！？])\s+|\n+", str(t).strip()) if x.strip()]


def _nouns(t):
    return {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", str(t)) if len(w) >= 2}


def _stem(w):
    return re.sub(r"(은|는|이|가|을|를|의|에|에서|으로|로|와|과|도|만|까지|부터|입니다|했습니다)$", "", w)


def _overlap(a, b):
    sa = {w[:2] for w in re.findall(r"[가-힣A-Za-z0-9]+", str(a)) if len(w) >= 1 and len(w[:2]) == 2 or len(w) >= 2}
    sb = {w[:2] for w in re.findall(r"[가-힣A-Za-z0-9]+", str(b)) if len(w) >= 2}
    stop = {"이번", "그런", "그리", "하지", "그래", "있습", "했습", "입니", "것은", "수가", "대한"}
    return len((sa & sb) - stop)


def check_longform(title, intro, sections, outro):
    """sections: [{'title','narration'}...] -> [(위치, 문제)] (비어 있으면 통과)"""
    out = []
    n = len(sections)
    L = len(re.sub(r"\s+", "", intro or ""))
    if L < 220:
        out.append(("오프닝", f"{L}자: 너무 짧음 (장면 + 다루는 것 + 끝까지 보면 얻는 것, 최소 220자)"))
    if not re.search(r"(다섯|여섯|네|세|두|[2-9])\s?(가지|번|건|장면|사건|이야기|곳)", intro or ""):
        out.append(("오프닝", "이 영상이 몇 가지를 다루는지 말하지 않음"))
    hit = sum(1 for s in sections if _overlap(s["title"], intro) or _overlap(s.get("title_en", ""), intro))
    if hit < max(2, n - 2):
        out.append(("오프닝", f"오프닝이 소개한 장 {hit}/{n}개 — 각 소주제가 무엇인지 알려 주기"))
    if not _overlap(title or "", intro or ""):
        out.append(("제목-오프닝", "제목의 핵심 단어가 오프닝에 없음 (제목과 오프닝이 이어져야 함)"))
    if not re.search(r"(끝까지|알게 됩니다|밝혀|답은|정체|무엇이었|왜|어떻게)", intro or ""):
        out.append(("오프닝", "끝까지 볼 이유(중심 질문·약속)가 없음"))
    yrs = 0
    for k, s in enumerate(sections, 1):
        ss = _sents(s["narration"])
        if not ss:
            out.append((f"{k}장", "내용 없음")); continue
        first3 = " ".join(ss[:4])
        if not _WHY.search(first3):
            out.append((f"{k}장", "초반에 '왜(동기·이유)'가 없음 — 사건 설명 전에 이유부터"))
        ys = sum(1 for x in ss if _YEARSENT.match(x))
        if ys >= 3:
            out.append((f"{k}장", f"연도로 시작하는 문장 {ys}개 — 연표 나열 느낌"))
        if k > 1:
            f = ss[0]
            if not _LINK.search(f) or _YEARSENT.match(f) and not _LINK.search(f):
                out.append((f"{k}장 연결", f"첫 문장이 앞 장과 이어지지 않음: '{f[:30]}…'"))
            prev_last = _sents(sections[k - 2]["narration"])[-1]
            if _overlap(prev_last, " ".join(ss[:2])) == 0 and not re.search(r"(앞|이번|같은 시기|이 무기|이 사고|이 일)", " ".join(ss[:2])):
                out.append((f"{k}장 연결", "앞 장 마지막 문장과 겹치는 말이 없음 — 앞 장의 결과를 받아서 시작"))
        if k < n and not _OPEN.search(ss[-1]):
            out.append((f"{k}장 끝", f"다음 장으로 이어지는 열린 고리가 약함: '{ss[-1][:30]}…'"))
        if len(re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", s["narration"])) > 14:
            out.append((f"{k}장", "숫자가 너무 많음 — 핵심 숫자 몇 개만"))
    if outro:
        if _overlap(outro, intro) < 2:
            out.append(("엔딩", "오프닝의 장면·핵심어를 회수하지 않음 (약속 회수)"))
        if re.search(r"구독|좋아요|알림", outro):
            out.append(("엔딩", "구독·좋아요 요청 금지"))
    return out


_TURN = re.compile(r"(그런데|하지만|그러나|문제는|그러자|알고 보니|사실은|반면|오히려|그럼에도|뜻밖에|그때)")
_FEEL = re.compile(r"(충격적|엄청난|어마어마|경악|끔찍한|믿을 수 없|상상도 못)")


def check_hook(first):
    """첫 문장 점검 (실측: 조회 700+ 47개는 첫 문장에 숫자·연도 74%, 질문형 32%; 조회 150 미만 124개는 27%, 44%)"""
    out = []
    if not re.search(r"\d", first):
        out.append("첫 문장에 숫자·연도·규모가 없음 — '누가 무엇을 해서 어떤 결과' + 숫자 하나로 시작")
    if first.rstrip().endswith("?") or re.search(r"(까요|일까|할까|나요)[?]?$", first.rstrip(" ?!.")):
        out.append("첫 문장이 질문형 — 사건을 단정문으로 던지기")
    return out


def check_short(text):
    """쇼츠 대본 구조 점검 -> 문제 문자열 목록 (가볍게: 동기·전환·회수·감정어)"""
    ss = _sents(text)
    out = []
    out += check_hook(ss[0] if ss else "")
    if len(ss) < 5:
        return out
    if not _WHY.search(" ".join(ss[:-1])):
        out.append("동기('왜 그랬나·무엇이 두려웠나') 문장이 없음 — 사건 사이에 이유를 한 문장 넣기")
    if not _TURN.search(" ".join(ss[1:-1])):
        out.append("중간에 반전·전환('그런데/하지만/알고 보니') 문장이 없음 — 예상을 뒤집는 지점 만들기")
    if _overlap(ss[0], ss[-1]) == 0:
        out.append("마지막 문장이 첫 문장이 연 궁금증과 이어지지 않음 — 첫 문장의 대상·장면을 마지막에 다시 꺼내 답하기")
    m = _FEEL.search(text)
    if m:
        out.append(f"감정을 직접 말하는 표현 '{m.group(0)}' — 장면·숫자로 대체")
    return out


def check_deep(src):
    d = json.loads((Path(__file__).parent / "deep_db.json").read_text(encoding="utf-8"))[str(src)]
    th = d.get("thumb") or {}
    title = d.get("video_title") or th.get("big") or ""
    return check_longform(title, d.get("intro_text", ""), d["sections"], d.get("outro_text", ""))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "deep":
        r = check_deep(sys.argv[2])
        for w, m in r:
            print(f"- {w}: {m}")
        print("통과" if not r else f"문제 {len(r)}건")
    else:
        print(PRINCIPLES)
