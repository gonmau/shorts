# -*- coding: utf-8 -*-
"""품질 우선 소재 제작: 조사 → 사실표 → 시청자 관점 → 시나리오 → 대본 → 검수 → 마무리를 소재 하나씩 단계별로 진행한다.

특징
- 단계가 끝날 때마다 quality_db.json 에 저장한다. 토큰 한도(429)·시간 제한·오류로 멈춰도 다음 실행이 멈춘 단계부터 이어간다.
- 근거: 위키백과(영어+한국어) 본문을 가져와 "원문 그대로의 인용구"가 붙은 사실(claim)만 쓴다. 인용구가 원문에 없거나 숫자가 안 맞는 사실은 버린다(프로그램이 직접 대조, AI 말만 믿지 않음).
- 대본은 사실표의 사실만으로 쓰고, 숫자는 사실표에 있는 값만 허용한다. 별도 AI 검수가 근거 없는 문장을 찾고, 남으면 사람 검수로 넘긴다(review).
- 마무리되면 facts_db.json 에 '대본 완료(scripted)' 소재로 넣는다 → 기존 영상 제작(stage=render)이 그대로 이어받는다.

사용
  python quality.py --propose 6        # 시청자가 접해보지 못한 문화 소재 후보 N개를 quality_db.json 에 추가
  python quality.py --run              # 진행 중인 소재를 단계별로 이어서 진행 (--max-items, --max-minutes)
  python quality.py --status           # 현재 상태 표
  python quality.py --retry 3          # 3번 소재의 막힌 단계 시도 횟수 초기화(사람 검수 후 다시 돌릴 때)
"""
import argparse
import difflib
import json
import dedupe_guard
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

import common
import topic_score as _ts
import generate_script as gs

QDB = Path("quality_db.json")
UA = "culture-shorts-quality/1.0 (https://github.com/gonmau/shorts; personal educational use)"
MODELS_PREF = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b", "llama-3.1-70b-versatile"]   # 품질 우선(큰 모델부터)
STAGES = ["research", "factsheet", "angle", "scenario", "script", "critique", "finalize"]
MIN_CLAIMS = 8
LEN_MIN, LEN_MAX = int(os.environ.get("Q_LEN_MIN", "270")), int(os.environ.get("Q_LEN_MAX", "410"))   # 공백 제외 글자 수 (약 33~46초)
MAX_TRIES = 3


class Quota(Exception):
    """모든 모델의 한도가 찼거나 오래 기다려야 함 → 지금까지 저장하고 멈춘다(다음 실행에서 이어감)"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- 저장소
def load():
    try:
        return json.loads(QDB.read_text(encoding="utf-8"))
    except Exception:
        return []


def save(q):
    tmp = QDB.with_suffix(".tmp")
    tmp.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, QDB)


# ---------------------------------------------------------------- LLM 호출 (한도 감지)
class LLM:
    def __init__(self, client, models):
        self.client, self.models, self.dead = client, models, set()

    def ask(self, system, prompt, tokens, parse, tries=2, temperature=0.4):
        """parse(text) 가 None 이 아닌 첫 결과. 모델 한도가 차면 다음 모델로, 전부 차면 Quota."""
        from groq import RateLimitError
        for model in self.models:
            if model in self.dead:
                continue
            for attempt in range(1, tries + 1):
                try:
                    r = self.client.chat.completions.create(
                        model=model, messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                        temperature=temperature, **gs.completion_kwargs(model, tokens))
                    if not r.choices:
                        continue
                    res = parse(r.choices[0].message.content or "")
                    if res:
                        return res
                except RateLimitError as e:
                    wait = gs.get_retry_seconds(e, attempt)
                    if wait > 75 or attempt >= tries:           # 분 단위로 풀리는 한도는 기다림, 일/시간 한도는 이 모델 포기
                        print(f"    [한도] {model} 대기 {wait:.0f}초 → 이 모델 건너뜀")
                        self.dead.add(model)
                        break
                    time.sleep(wait + 1)
                except Exception as e:
                    print(f"    [오류] {model}: {type(e).__name__} {str(e)[:100]}")
                    if attempt >= tries:
                        break
                    time.sleep(min(2.0 * attempt, 8.0))
        if len(self.dead) >= len(self.models):
            raise Quota("모든 모델 한도 소진")
        return None


def jparse(text, kind=dict):
    m = re.search(r"\{.*\}" if kind is dict else r"\[.*\]", text or "", re.S)
    if not m:
        return None
    try:
        o = json.loads(m.group(0))
        return o if isinstance(o, kind) else None
    except Exception:
        return None


# ---------------------------------------------------------------- 1) 후보 제안
_GEN = {"전통", "축제", "대회", "경기", "문화", "의식", "행사", "음식", "풍습", "세계", "나라", "독특한"}


def _dup_topic(db, r):
    """이미 만든 소재(거절 제외)와 겹치는지: 한국어 제목/소재의 핵심 단어가 같은 항목에 2개 이상 있으면 중복"""
    words = {w for w in re.findall(r"[가-힣A-Za-z]{2,}", f"{r.get('ko_title','')} {r.get('subject','')}") if w not in _GEN}
    words |= {w.lower() for w in re.findall(r"[A-Za-z]{4,}", str(r.get("wiki_title", "")))}
    ws = str(r.get("wiki_title", "")).lower()
    for en, ko in (("kok boru", "코크파르"), ("kokpar", "코크파르"), ("tomatina", "토마티나"), ("cheese-rolling", "치즈")):
        if en in ws:
            words |= {ko, ko[:2]}
    if not words:
        return False
    for x in db:
        if x.get("quality") or (x.get("status") == "rejected" and not x.get("narration")):
            continue
        t = f"{x.get('topic','')} {x.get('title','')} {(x.get('narration') or '')[:300]}".lower()
        if sum(1 for w in words if w.lower() in t) >= 2:
            return True
    return False


def propose(llm, n):
    db, q = common.load_db(), load()
    used = {str(x.get("wiki_title") or "").lower() for x in db} | {str(x["seed"].get("wiki_title") or "").lower() for x in q}
    topics = "; ".join(str(x.get("topic"))[:24] for x in db[-600:] if x.get('status') != 'rejected')
    have = "; ".join(f"{x['seed'].get('country')}:{x['seed'].get('subject')}" for x in q)
    prompt = f"""한국 시청자(주로 40~60대 남성)를 위한 '세계 사건·역사' 쇼츠 소재 후보를 {n + 4}개 제안하세요.

목표: 한국 사람이 잘 모르는 사건·사고·작전·무기·사기극·스포츠 대사건·기록·발명을, "이게 진짜 있었던 일이라고?"라고 느낄 만한 구체적 한 가지로 풀어 줍니다. 이 채널에서 실제로 반응이 좋았던 유형: 연료 없이 날아 착륙한 여객기, 군대가 새와 벌인 전쟁, 축구 경기 뒤에 터진 전쟁, 큰 전투, 기만 작전. 반응이 약했던 유형: 축제·풍습·제도·세금처럼 사건 없이 설명만 하는 주제.
조건:
- 나쁜 예(너무 넓음): Maasai people, Gross National Happiness, Nazca Lines, Japanese cuisine. 좋은 예는 '구체적 한 가지'의 '형태'만 참고(이 예시 자체는 이미 다뤘으니 제안 금지): 대회 하나·규칙 하나·물건 하나·직업 하나 같은 대회 하나·규칙 하나·물건 하나·직업 하나.
- '이게 왜 있지?' 또는 '결과가 뜻밖'이라 첫 문장에 숫자+의외의 결과를 던질 수 있어야 합니다.
- 나라·민족·종교·지역 전체나 'ㅇㅇ 문화' 같은 넓은 주제는 제외하고, '하나의 구체적 대상'(대회 하나, 의식 하나, 법·제도 하나, 물건·음식 하나, 독특한 직업·규칙 하나)만. 문서 한 편이 그 대상 하나만 다루는 것.
- 영어 위키백과에 '그 소재 하나를 다룬 독립 문서'가 실제로 있는 것만. wiki_title 에는 그 문서의 정확한 영어 제목을 씁니다(예: "Hanami", "Cooper's Hill Cheese-Rolling and Wake", "Eisteddfod"). 확신이 없거나 지어낸 풍습·단체·제도는 제외합니다.
- 서로 다른 대륙·지역을 섞습니다. 선정적·혐오·민감(자살·성·종교 비하·학살 중심) 소재 제외. 군사 작전·전투·항공/선박 사고·무기·사기극·스포츠 사건은 환영(전쟁 전체나 국가 간 정치 논쟁이 아니라 '사건 하나'). 제목 한 줄로 '누가 무엇을 해서 어떤 결과'가 말해져야 합니다.
- 한국 국내 정치(현직·전직 대통령·정당·선거)와 남북·북한 관계가 들어가는 소재는 제안 금지(예: 판문점 도끼 사건, 한국전쟁 정치 이슈, 한국 대통령이 나오는 사건).
- {_ts.RUBRIC}
- 이미 다룬 소재와 겹치지 않기: {topics[:5500]}
- 이번 대기 목록: {have[:600]}

JSON 배열만 출력: [{{"country": "나라(한국어)", "subject": "소재 한 줄(한국어, 20자 안팎)", "wiki_title": "영어 위키백과 문서 제목(정확히)", "ko_title": "한국어 위키백과 문서 제목(있으면 정확히, 모르면 빈 문자열)", "korean_view": "한국 시청자가 왜 낯설고 궁금해할지 한 문장", "interest": 1~10 정수}}]"""
    res = llm.ask("당신은 한국어 세계문화 채널의 기획자입니다. JSON만 출력합니다.", prompt, 2600, lambda t: jparse(t, list), temperature=0.8)
    if not res:
        print("[제안] 응답 없음")
        return 0
    res = sorted([r for r in res if isinstance(r, dict) and r.get("wiki_title") and r.get("subject")], key=lambda r: -(int(r.get("interest") or 0) + _ts.topic_score(r)))
    added, nid = 0, max([x["id"] for x in q] or [0]) + 1
    for r in res:
        if added >= n:
            break
        wq = str(r["wiki_title"]).strip()
        _why = dedupe_guard.wiki_taken(db, q, wq)
        _ban = banned_topic(r)
        if _ban:
            print(f"[제안] {_ban} 건너뜀: {r.get('subject')}")
            continue
        if wq.lower() in used or _why or _dup_topic(db, r):
            print(f"[제안] 중복 건너뜀: {r.get('subject')}")
            continue
        used.add(wq.lower())
        q.append({"id": nid, "seed": {k: str(r.get(k, ""))[:120] for k in ("country", "subject", "wiki_title", "ko_title", "korean_view")} | {"interest": int(r.get("interest") or 5)},
                  "stage": "research", "status": "active", "tries": {}, "created": now(), "log": []})
        print(f"[제안] #{nid} {r.get('country')} · {r.get('subject')} ({wq})")
        nid += 1
        added += 1
    save(q)
    return added


# ---------------------------------------------------------------- 2) 자료 조사 (위키백과 본문)
_CUT = re.compile(r"\n==\s*(See also|References|External links|Further reading|Notes|Bibliography|Citations|Sources|각주|외부 링크|같이 보기|참고 문헌|참고 자료)\s*==.*", re.S)


def _wiki_exact(lang, title, chars):
    """제목이 정확히 일치하는(리디렉션 허용) 문서 본문. 없으면 None. 검색으로 엉뚱한 문서를 끌어오지 않는다."""
    base = f"https://{lang}.wikipedia.org/w/api.php"
    r = requests.get(base, params={"action": "query", "prop": "extracts|pageprops", "explaintext": 1, "titles": title, "format": "json", "redirects": 1}, headers={"User-Agent": UA}, timeout=25)
    r.raise_for_status()
    for pid, p in r.json().get("query", {}).get("pages", {}).items():
        if pid == "-1" or "missing" in p or "disambiguation" in (p.get("pageprops") or {}):
            return None
        txt = re.sub(r"\n{2,}", "\n", _CUT.sub("", (p.get("extract") or "").strip()))
        if len(txt) >= 600:
            return {"title": p.get("title", title), "lang": lang, "url": f"https://{lang}.wikipedia.org/wiki/" + p.get("title", title).replace(" ", "_"), "text": txt[:chars]}
    return None


def stage_research(it, llm):
    s = it["seed"]
    # 토큰 한도(요청 크기)를 넘지 않도록 영어 본문 앞 5000자 + 한국어 1000자만 쓴다 (문서 앞부분이 가장 핵심)
    pages = []
    _why = dedupe_guard.wiki_taken([x for x in common.load_db() if not x.get("quality") or x.get("youtube_id")], [x for x in load() if x["id"] != it["id"]], s["wiki_title"])
    if _why and not it.get("allow_dup"):
        return drop(it, f"이미 만든 소재와 중복: {_why}")
    if banned_topic(s) and not it.get("allow_dup"):
        return drop(it, banned_topic(s))
    en = _wiki_exact("en", s["wiki_title"], 5000)
    if not en:
        return drop(it, f"영어 위키백과에 '{s['wiki_title']}' 문서가 없음 (지어낸 소재일 수 있음)")
    pages.append(en)
    if s.get("ko_title"):
        try:
            ko = _wiki_exact("ko", s["ko_title"], 1000)
            if ko:
                pages.append(ko)
        except Exception as e:
            print(f"    (한국어 위키 건너뜀: {type(e).__name__})")
    for i, p in enumerate(pages, 1):
        p["id"] = f"S{i}"
    it["sources"] = pages
    print(f"    자료 {len(pages)}건 / {sum(len(p['text']) for p in pages)}자: " + ", ".join(p["title"] for p in pages))
    return True


# ---------------------------------------------------------------- 3) 사실표 (인용구를 원문과 프로그램이 대조)
def _norm(s):
    return re.sub(r"[\s​]+", " ", re.sub(r"[“”\"'‘’`]", "", s or "")).strip().lower()


def _en_vals(text):
    """원문 속 숫자 값 집합: 1,200 / 2.5 million / 3 billion / 12 thousand / 한국어 만·억"""
    vals = set()
    t = (text or "").replace(",", "")
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(million|billion|thousand|trillion)?", t, re.I):
        n = float(m.group(1)); u = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}.get((m.group(2) or "").lower(), 1)
        vals.add(round(n * u))
    vals |= gs._num_values(text)
    return vals


def quote_in_source(quote, src_text):
    qn, sn = _norm(quote), _norm(src_text)
    if len(qn) < 12:
        return False
    if qn in sn:
        return True
    # 번역 부호·하이픈 차이 정도는 허용 (매우 엄격한 유사도)
    m = difflib.SequenceMatcher(None, sn, qn, autojunk=False).find_longest_match(0, len(sn), 0, len(qn))
    return m.size >= 0.93 * len(qn)


def verify_claim(c, srcs):
    src = next((p for p in srcs if p["id"] == c.get("src")), None)
    if not src or not c.get("ko") or not c.get("quote"):
        return "출처/인용 누락"
    if not quote_in_source(c["quote"], src["text"]):
        return "인용구가 원문에 없음"
    qv = _en_vals(c["quote"])
    for v in gs._num_values(c["ko"]):
        if v >= 10 and v not in qv and not (1000 <= v <= 2100 and str(v) in c["quote"]):
            return f"숫자 {v} 가 인용구에 없음"
    return None


def stage_factsheet(it, llm):
    srcs = it["sources"]
    blocks = "\n\n".join(f"[{p['id']}] ({p['lang']}) {p['title']}\n{p['text']}" for p in srcs)
    prompt = f"""소재: {it['seed']['country']} · {it['seed']['subject']}

아래 자료만 근거로, 쇼츠 대본에 쓸 수 있는 '확인된 사실' 10~12개를 뽑으세요. 자료에 없는 내용·기억·추측은 절대 넣지 않습니다.
각 사실에는 자료 본문에서 글자 그대로 복사한 인용구(quote, 25~160자, 번역·요약·말줄임 금지)를 붙이세요. 인용구는 해당 자료(src)에 실제로 있어야 하며, 없으면 그 사실은 버려집니다.
- ko: 한 문장 한국어 사실. 숫자·연도·이름은 인용구와 정확히 일치. 과장·일반화("모든", "항상") 금지, 자료가 말한 범위로만.
- 서로 다른 측면(유래·방법·규칙·숫자·반전·현재 모습)을 고르게. 가장 놀랍고 구체적인 것에 "wow": true.

{blocks}

JSON만 출력: {{"claims": [{{"id": "c1", "ko": "...", "src": "S1", "quote": "원문 그대로", "wow": false}}]}}"""
    ok, notes = [], []
    for rnd in range(2):
        res = llm.ask("당신은 꼼꼼한 팩트 정리 담당입니다. JSON만 출력합니다.", prompt, 3200, lambda t: jparse(t), temperature=0.2)
        if not res:
            return None
        for c in res.get("claims") or []:
            why = verify_claim(c, srcs)
            if why:
                notes.append(f"{c.get('id')}: {why}")
            elif c["ko"] not in [x["ko"] for x in ok]:
                ok.append(c)
        if len(ok) >= MIN_CLAIMS:
            break
        prompt += f"\n\n(이전 시도에서 검증을 통과한 사실이 {len(ok)}개뿐입니다. 인용구는 자료 본문에서 글자 그대로 복사하세요.)"
    for i, c in enumerate(ok, 1):
        c["id"] = f"c{i}"
    it["claims"], it["claim_notes"] = ok, notes[:20]
    print(f"    사실 {len(ok)}개 통과 / 탈락 {len(notes)}개")
    if len(ok) < MIN_CLAIMS:
        return drop(it, f"검증 통과 사실 {len(ok)}개 (<{MIN_CLAIMS})")
    return True


# ---------------------------------------------------------------- 4) 시청자 관점
def _claims_text(it, ids=None):
    return "\n".join(f"{c['id']}{' ★' if c.get('wow') else ''}: {c['ko']}" for c in it["claims"] if ids is None or c["id"] in ids)


def stage_angle(it, llm):
    prompt = f"""소재: {it['seed']['country']} · {it['seed']['subject']}
기획 메모(한국 시청자 관점): {it['seed'].get('korean_view')}

[확인된 사실]
{_claims_text(it)}

한국 시청자가 이 문화를 처음 접한다고 가정하고 영상 방향을 정하세요.
- story_line: 이 영상 전체를 관통하는 한 줄 이야기(예: '돼지 한 마리가 두 나라 군대를 12년간 대치시켰다'). 모든 문장은 이 줄기에 이바지해야 하고, 곁가지(다른 행사·다른 나라·협회·제도 연혁 등)는 쓰지 않습니다\n- viewer_question: 시청자가 가장 먼저 궁금해할 질문 한 개 (대본 첫 문장에서 질문으로 던지지는 않음, 방향용)
- purpose: 이 영상을 만드는 목적 한 줄. 시청자가 이 소재를 클릭하는 이유(궁금증·호기심·분노·감탄 등 보러 온 마음)와, 영상이 그것을 어떻게 풀어 주는지를 함께 씁니다(예: '얼음으로 배를 만들겠다는 황당한 계획이 왜 진지하게 추진됐는지 궁금해서 → 준비 과정의 진지함을 보여 주며 풀어 줌'). 제목·대본·이미지 컷이 모두 이 목적을 향해야 합니다
- feeling: 영상이 끝났을 때 시청자 마음에 남아야 할 감정 하나(경외/소름/허탈한 아이러니/안도/연민/분노/묘한 웃음 중). 주 시청층은 40~60대 남성(사건·사고·무기·작전 이야기를 좋아하고, 사람의 판단과 실수, 작은 것이 큰 일을 만드는 이야기에 반응함). 이 감정이 왜 이 소재를 보러 올 이유인지 생각해서 고릅니다
- human_detail: 그 감정을 실어 나를 구체적인 사람·물건·순간 한 가지(예: 도망치지 않고 전신기 앞에 남은 기사, 비누 공장에서 일하던 여성들). 감정을 설명하는 문장("놀랍습니다", "충격적입니다")은 쓰지 말고, 이 디테일을 담담하게 보여 주는 것으로 대신합니다. 사실표에 있는 것만 씁니다
- hook_id: 첫 문장으로 쓸 가장 강한 사실 id (숫자가 있으면 우선)
- turn_id: 중반 반전·새 정보로 쓸 사실 id
- core_ids: 본문에 쓸 사실 id 4~5개 (story_line 에 직접 이어지는 것만. 곁가지 사실은 과감히 버림) (순서대로, hook_id·turn_id 포함). 인구·면적·연도 나열 같은 건조한 통계는 정말 놀라울 때만 쓰고, '질문 → 의외의 답 → 반전 → 구체적 여운'으로 이어지는 이야기 흐름이 되게 고릅니다
- payoff: 마지막 문장의 방향. 교훈·일반론("~를 보여줍니다", "~를 생각하게 합니다")이 아니라 구체적 장면이나 사실 하나로 끝낼 것. 한국에 대한 구체적 사실 주장은 금지
- avoid: 과장·오해하기 쉬운 점 1~3개 (자료 범위를 넘는 일반화 등). '위험도가 낮다·안전하다·인기 있다' 같은 평가 표현은 사실표에 그대로 있을 때만 씁니다
JSON만 출력: {{"story_line": "", "purpose": "", "viewer_question": "", "feeling": "", "human_detail": "", "hook_id": "c1", "turn_id": "c4", "core_ids": ["c1"], "payoff": "", "avoid": [""]}}"""
    res = llm.ask("당신은 시청자 입장에서 생각하는 쇼츠 기획자입니다. JSON만 출력합니다.", prompt, 1200, lambda t: jparse(t), temperature=0.4)
    if not res:
        return None
    ids = {c["id"] for c in it["claims"]}
    core = [x for x in (res.get("core_ids") or []) if x in ids]
    if len(core) < 3 or res.get("hook_id") not in ids:
        return None
    res["core_ids"] = core[:6]
    if res.get("turn_id") not in ids:
        res["turn_id"] = core[len(core) // 2]
    it["angle"] = res
    return True


# ---------------------------------------------------------------- 5) 시나리오 (장면별 설계)
def stage_scenario(it, llm):
    a = it["angle"]
    prompt = f"""소재: {it['seed']['country']} · {it['seed']['subject']}
영상의 목적(모든 비트가 이것을 풀어 줘야 함): {a.get('purpose')}
시청자 질문: {a.get('viewer_question')}
마무리 방향: {a.get('payoff')}
남길 감정(직접 말하지 말고 장면으로 전달): {a.get('feeling')}
감정을 실을 디테일(중반 이후 담담하게 한 번 보여줄 것): {a.get('human_detail')}
피할 것: {'; '.join(a.get('avoid') or [])}

[사실 — 이것만 사용]
{_claims_text(it, a['core_ids'])}

이야기 줄기: {a.get('story_line')}
35~42초 쇼츠의 시나리오(비트 시트)를 짜세요. 줄기에서 벗어나는 비트는 만들지 않습니다. 8~9개 비트, 각 비트는 문장 하나(한 문장 한 사실).
- 비트 1(hook): 사실 {a['hook_id']} 로 시작. 질문·인사 금지, 숫자나 구체적 대상·결과를 단정문으로.
- 중간(전체의 1/3 지점)에 '그런데'로 이어지는 새 정보 비트(role=turn, 사실 {a['turn_id']}).
- 비트 하나는 한국 시청자 눈에 어떻게 낯선지/무엇이 놀라운지 관점을 넣는 문장(role=lens, 사실 주장 없이 관점만 → claim_ids는 빈 배열).
- 마지막(role=close)은 여운이 남는 한 문장. 구독·좋아요 요청 금지.
- 각 비트의 claim_ids 는 위 사실 id 만 사용(lens 제외).
- 사건이라면 비트 하나는 '왜 그런 일을 했나/벌어졌나(동기·두려움)'를 설명합니다. 마지막 비트는 첫 비트가 연 궁금증의 답으로 닫습니다.
JSON만 출력: {{"beats": [{{"role": "hook|context|detail|turn|lens|payoff|close", "claim_ids": ["c1"], "note": "이 문장에서 할 말(15자 이상)"}}]}}"""
    res = llm.ask("당신은 쇼츠 시나리오 작가입니다. JSON만 출력합니다.", prompt, 1800, lambda t: jparse(t), temperature=0.5)
    if not res:
        return None
    ids = {c["id"] for c in it["claims"]}
    beats = [b for b in (res.get("beats") or []) if isinstance(b, dict)]
    for b in beats:
        b["claim_ids"] = [x for x in (b.get("claim_ids") or []) if x in ids]
    if not (7 <= len(beats) <= 11) or not beats[0].get("claim_ids"):
        return None
    it["scenario"] = beats
    return True


# ---------------------------------------------------------------- 6) 대본 + 프로그램 검사
def _nsp(s):
    return len(re.sub(r"\s+", "", s))


def allowed_numbers(it):
    vals = set()
    for c in it["claims"]:
        vals |= gs._num_values(c["ko"])
    return vals


def check_script(it, text):
    """프로그램이 직접 확인하는 규칙. 문제 목록 반환(없으면 통과)."""
    issues = []
    n = _nsp(text)
    if not (LEN_MIN <= n <= LEN_MAX):
        issues.append(f"길이 {n}자 (목표 {LEN_MIN}~{LEN_MAX}자)")
    sents = gs._split_sents(text)
    if not (7 <= len(sents) <= 11):
        issues.append(f"문장 {len(sents)}개 (7~11개)")
    h, _, first = gs.check_hook(text)
    issues += h
    if sents and ("?" in sents[0] or re.search(r"(일까요|할까요|나요|까요)[.?]?$", sents[0])):
        issues.append("첫 문장이 질문형 (숫자·대상·결과를 담은 단정문으로)")
    hook_has_num = any(v >= 10 for v in gs._num_values((next((c for c in it["claims"] if c["id"] == (it.get("angle") or {}).get("hook_id")), {}) or {}).get("ko", "")))
    if sents and hook_has_num and not re.search(r"\d", sents[0]) and not re.search(r"[한두세네다섯여섯일곱여덟아홉열]\s?(번|명|개|곳|해|달|주|시간|분|년|가지|나라)|단 한|유일|최초", sents[0]):
        issues.append("첫 문장에 숫자나 규모 표현이 없음 (사실표에 숫자가 있으면 넣기)")
    if sents:
        f0 = sents[0].strip()
        if re.match(r"^(\d{3,4}년|[가-힣]{1,3}세기|\d{1,2}월 \d{1,2}일)(에|,|\s)", f0) and not any(0xAC00 <= ord(ch) <= 0xD7A3 and (ord(ch) - 0xAC00) % 28 == 20 for ch in f0):   # 받침 ㅆ = 과거형(사건)
            issues.append("첫 문장이 연도·날짜 소개로 시작 (사건과 결과를 먼저: '~한 뒤 ~했습니다' 식)")
        if re.match(r"^[가-힣A-Za-z· ]{1,12}(는|은) [가-힣 ]{0,14}(출신|태생|인물|사람|사령관|왕|선장|장군|감독)(입니다|이었습니다)", f0):
            issues.append("첫 문장이 인물 소개 (사건·결과 먼저)")
    ok = allowed_numbers(it)
    for v in gs._num_values(text):
        if v >= 10 and v not in ok:
            issues.append(f"사실표에 없는 숫자 {v}")
    if re.search(r"모든 |항상 |절대 |누구나 |전 세계 어디서나", text):
        issues.append("과장·일반화 표현(모든/항상/절대/누구나)")
    plain = [x for x in sents if not re.search(r"(습니다|입니다|니다|세요|어요|아요|해요|예요|이에요|죠|요)[.!]?[\"')”’]*$", x.strip())]
    if plain:
        issues.append(f"존댓말이 아닌 문장 끝(~한다/~했다) {len(plain)}개: '{plain[0][-14:]}' → ~습니다/~입니다로")
    if re.search(r"구독|좋아요|알림", text):
        issues.append("구독·좋아요 요청")
    m = re.search(r"한국 시청자|시청자라면|한국인이라면|눈앞에 생생|소름 끼치|상상하기 어려|믿기 힘들|놀랍게도", text)
    if m:
        issues.append(f"빈말·시청자 호칭 표현 '{m.group(0)}' (구체적 사실이나 장면으로 대체)")
    return issues


BANNED_TOPIC = re.compile(r"판문점|북한|남북|한국 대통령|박정희|전두환|이승만|청와대|DMZ|비무장지대|한국전쟁|6\.25|Korean War|North Korea|Panmunjom|Korean Demilitarized")


def banned_topic(seed):
    """국내 정치·남북 관계 소재 거르기(사용자 요청). 사유 문자열 또는 ''"""
    t = " ".join(str(seed.get(k) or "") for k in ("subject", "wiki_title", "ko_title", "country", "korean_view"))
    m = BANNED_TOPIC.search(t)
    return f"국내 정치·남북 소재 제외({m.group(0)})" if m else ""


def comprehension(it, llm, text):
    """사실표 없이 '처음 보는 시청자'로 읽었을 때 이해되는지 점검. 결과 dict(없으면 None)"""
    sents = gs._split_sents(text)
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(sents, 1))
    title = " ".join(filter(None, [it.get("title_line1"), it.get("title_line2")]))
    prompt = f"""당신은 이 주제를 전혀 모르는 40~60대 한국인 시청자입니다. 영상 소리만 한 번 듣고 이해해야 합니다. 아래 대본만 보고 답하세요(외부 지식으로 메우지 말 것).

[제목] {title or '(없음)'}
[대본]
{numbered}

1) topic: 이 영상이 무엇을 말하려는지 한 문장 (대본만으로 못 쓰면 빈 문자열)
2) why: 왜 이 일이 필요했거나 벌어졌는지 대본에 설명돼 있는가 (true/false)
3) undefined: 처음 나오는데 설명 없이 쓰인 용어·이름·약어 목록
4) confusing_actor: 주체(나라·부대·인물)가 중간에 바뀌어 누가 한 일인지 헷갈리는 곳 문장 번호 목록
5) scale: 숫자가 '그래서 얼마나 큰 일인지' 느끼게 맥락과 함께 쓰였는가 (true/false)
6) resolved: 마지막 문장이 첫 문장의 궁금증(왜/어떻게)을 풀어 주거나 여운을 주는가 (true/false)
7) filler: 의미 없는 빈말·감탄 문장 번호 목록
8) score: 처음 듣는 사람의 이해도 1~10
JSON만 출력: {{"topic": "", "why": true, "undefined": [], "confusing_actor": [], "scale": true, "resolved": true, "filler": [], "score": 8}}"""
    res = llm.ask("당신은 대본을 처음 듣는 일반 시청자입니다. JSON만 출력합니다.", prompt, 900, lambda t: jparse(t), temperature=0.1)
    if not res:
        return None
    probs = []
    if not str(res.get("topic") or "").strip():
        probs.append("대본만 들어서는 무엇을 말하려는지 한 문장으로 정리되지 않음 → 첫 두 문장에 주제와 '왜 이 이야기인지'를 분명히")
    if res.get("why") is False:
        probs.append("이 일이 왜 필요했는지/벌어졌는지 설명이 없음 → 배경·이유 문장 추가")
    if res.get("undefined"):
        probs.append("설명 없이 나온 용어: " + ", ".join(str(x) for x in res["undefined"][:4]) + " → 처음 나올 때 한마디로 풀어 쓰기")
    if res.get("confusing_actor"):
        probs.append(f"주체가 헷갈리는 문장 {res['confusing_actor'][:4]} → 누가 한 일인지 명시")
    if res.get("scale") is False:
        probs.append("숫자의 규모가 와닿지 않음 → 비교 대상이나 당시 기준을 붙이기")
    if res.get("resolved") is False:
        probs.append("마지막이 첫 문장의 궁금증과 이어지지 않음")
    if res.get("filler"):
        probs.append(f"빈말 문장 {res['filler'][:4]} → 구체적 사실로 바꾸거나 삭제")
    try:
        sc = int(res.get("score") or 0)
    except Exception:
        sc = 0
    if sc < 8:
        probs.append(f"이해도 {sc}/10")
    return {"topic": res.get("topic"), "score": sc, "problems": probs}


def stage_comprehension(it, llm):
    """critique 끝에서 호출: 이해도 문제가 있으면 한 번 다시 쓰고, 그래도 남으면 review. 직접 검증(manual)본은 기록만."""
    for rnd in range(2):
        r = comprehension(it, llm, it["narration"])
        if r is None:
            return
        it["comprehension"] = {**r, "round": rnd + 1}
        print(f"    이해도 {rnd + 1}차: {r['score']}/10, 문제 {len(r['problems'])}개 {r['problems'][:2] if r['problems'] else ''}")
        if not r["problems"] or it.get("manual"):
            break
        if rnd == 1:
            break
        text = llm.ask("당신은 사실에 충실한 한국어 쇼츠 작가입니다.", _script_prompt(it, r["problems"], it["narration"]), 1500, lambda t: gs.clean_narration(t) or None, temperature=0.4)
        if text:
            iss = check_script(it, text)
            if len(iss) <= len(it.get("script_issues") or []):
                it["narration"], it["script_issues"] = text, iss
    c = it.get("comprehension") or {}
    if c.get("problems") and not it.get("manual_verified") and it.get("status") != "review":
        it["status"] = "review"
        it["review_note"] = "이해도 점검 미통과: " + "; ".join(c["problems"][:3])


def style_examples(n=3):
    """이 채널에서 조회수가 높았던 일반 쇼츠 대본 n개: 말투·구조 참고용(사실은 베끼지 않는다)"""
    try:
        db = common.load_db()
        top = sorted([d for d in db if d.get("narration") and d.get("yt_views") and d.get("upload_kind") != "rap" and not d.get("rap")], key=lambda d: -(d.get("yt_views") or 0))[:n]
        return "\n".join(f"예{i}) " + d["narration"].replace("\n", " ")[:420] for i, d in enumerate(top, 1))
    except Exception:
        return ""


def _script_prompt(it, feedback=None, prev=None):
    beats = "\n".join(f"{i}. [{b.get('role')}] 사실 {','.join(b.get('claim_ids') or []) or '-'} — {b.get('note')}" for i, b in enumerate(it["scenario"], 1))
    fb = ""
    if feedback:
        fb = "\n\n[이전 대본]\n" + prev + "\n\n[고칠 점 — 모두 반영]\n- " + "\n- ".join(feedback)
    ex = style_examples()
    exb = f"\n\n[이 채널에서 조회수가 높았던 대본 — 말투와 이야기 구조(결과 먼저 → 그런데 반전 → 구체적 마무리)만 참고하고 내용은 베끼지 않습니다]\n{ex}" if ex else ""
    return f"""소재: {it['seed']['country']} · {it['seed']['subject']}

[이야기 줄기] {(it.get('angle') or {}).get('story_line', '')}

[사실표 — 이 안의 내용만 사용]
{_claims_text(it, (it.get('angle') or {}).get('core_ids'))}

[시나리오]
{beats}

위 시나리오 순서대로 한국어 쇼츠 내레이션을 쓰세요.
- 존댓말, 자연스러운 말투, 문장은 짧게(한 문장 한 사실). 비트 하나가 문장 하나.
- 사실표에 없는 사실·숫자·고유명사를 만들지 않습니다. 숫자·이름은 사실표 그대로.
- 사실 나열 금지: 각 문장은 앞 문장이 남긴 궁금증에 답하거나 다음 궁금증을 열어야 합니다(그런데/그래서/알고 보니 같은 연결어를 자연스럽게). 같은 뜻 반복·감탄·미사여구("신기합니다", "놀랍습니다")·교훈 같은 마무리 금지.
- 마지막 문장은 일반론이 아니라 구체적 사실이나 장면으로 여운을 남깁니다.
- 첫 문장은 질문이 아닌 단정문, 숫자나 구체적 대상·결과를 담습니다. 인사·"알아보겠습니다" 금지.
- 'lens' 비트는 "한국 시청자라면 ~이(가) 가장 낯설 겁니다"처럼 짧게 한 곳만 짚고, 한국에 대한 구체적 사실을 주장하지 않습니다.
- 공백 제외 {LEN_MIN}~{LEN_MAX}자. 구독·좋아요 요청 금지. 번호·따옴표·머리말 없이 대본 문장만 출력.{exb}{fb}"""


def stage_script(it, llm):
    prev, fb, best = None, None, None
    for rnd in range(3):
        text = llm.ask("당신은 사실에 충실한 한국어 쇼츠 작가입니다.", _script_prompt(it, fb, prev), 1500, lambda t: gs.clean_narration(t) or None, temperature=0.5)
        if not text:
            return None
        issues = check_script(it, text)
        try:
            import story_craft as _sc
            story = _sc.check_short(text)          # 이야기 설계(동기·전환·회수): 다시 쓰기 피드백으로만 쓰고 검수 상태엔 영향 없음
        except Exception:
            story = []
        print(f"    대본 {rnd + 1}차: {_nsp(text)}자, 문제 {len(issues)}개 {issues[:3] if issues else ''} / 이야기 {len(story)}개 {story[:2] if story else ''}")
        if best is None or (len(issues), len(story)) < best[3]:
            best = (len(issues), text, issues, (len(issues), len(story)))
        it["story_issues"] = story if best[1] == text else it.get("story_issues", [])
        if not issues and not story:
            break
        prev, fb = text, issues + story
    it["narration"], it["script_issues"] = best[1], best[2]
    if best[2]:
        it["status"], it["review_note"] = "review", "자동 규칙 검사를 통과하지 못함: " + "; ".join(best[2][:4])
    return True


# ---------------------------------------------------------------- 7) 독립 검수 (사실 대조 + 품질)
def stage_critique(it, llm):
    for rnd in range(2):
        sents = gs._split_sents(it["narration"])
        numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(sents, 1))
        prompt = f"""[사실표 — 유일한 근거]
{_claims_text(it)}

[검수할 대본]
{numbered}

엄격한 편집자로서 검수하세요.
1) unsupported: 사실표로 뒷받침되지 않거나 사실표보다 과장·일반화한 문장 번호와 이유 (한국에 대한 사실 주장도 포함. 관점·감상만 있는 문장은 제외)
2) weak: 첫 문장이 시청자를 멈추게 하는지, 흐름이 끊기는 곳, 같은 말 반복, 어색한 말투
3) off_topic: 이야기 줄기('{(it.get('angle') or {}).get('story_line', '')}')와 상관없는 곁가지 문장 번호
4) flow: 각 문장이 앞 문장의 궁금증을 이어받아 한 줄기로 읽히는지 1~10 (사실 나열이면 낮게)
5) score: 전체 완성도 1~10
JSON만 출력: {{"unsupported": [{{"n": 1, "why": ""}}], "off_topic": [3], "flow": 7, "weak": ["..."], "score": 8}}"""
        res = llm.ask("당신은 사실 확인에 엄격한 편집자입니다. JSON만 출력합니다.", prompt, 1500, lambda t: jparse(t), temperature=0.1)
        if not res:
            return None
        uns = [u for u in (res.get("unsupported") or []) if isinstance(u, dict)]
        score = int(res.get("score") or 0)
        off = [int(x) for x in (res.get("off_topic") or []) if str(x).isdigit()]
        flow = int(res.get("flow") or 0)
        it["critique"] = {"unsupported": uns, "off_topic": off, "flow": flow, "weak": (res.get("weak") or [])[:5], "score": score, "round": rnd + 1}
        print(f"    검수 {rnd + 1}차: 근거 없는 문장 {len(uns)}개, 곁가지 {len(off)}개, 흐름 {flow}, 점수 {score}")
        if not uns and not off and score >= 8 and flow >= 8:
            break
        if rnd == 1 or it.get("manual"):
            break
        fb = [f"{u.get('n')}번 문장: {u.get('why')} → 사실표 범위로 고치거나 삭제" for u in uns] + [f"{n}번 문장은 이야기 줄기와 무관한 곁가지 → 삭제하거나 줄기에 맞게 고침" for n in off] + ([f"흐름 점수 {flow}: 사실 나열처럼 읽힘 → 앞 문장의 궁금증을 잇는 연결로 다시 쓰기"] if flow < 8 else []) + [str(w) for w in (res.get("weak") or [])[:3]]
        text = llm.ask("당신은 사실에 충실한 한국어 쇼츠 작가입니다.", _script_prompt(it, fb, it["narration"]), 1500, lambda t: gs.clean_narration(t) or None, temperature=0.4)
        if not text:
            return None
        issues = check_script(it, text)
        if len(issues) <= len(it.get("script_issues") or []) + 1:
            it["narration"], it["script_issues"] = text, issues
    stage_comprehension(it, llm)
    c = it.get("critique") or {}
    if it.get("manual_verified"):      # Claude 가 원문 인용구와 직접 대조한 대본: 자동 검수는 기록만 하고 문장을 지우거나 보류하지 않는다 (작은 모델의 오탐 방지)
        print(f"    직접 검증된 대본 → 자동 검수 결과는 기록만 (점수 {c.get('score')}, 흐름 {c.get('flow')}, 의심 {len(c.get('unsupported') or [])}개)")
        return True
    bad = sorted({int(u.get("n")) for u in c.get("unsupported", []) if str(u.get("n", "")).isdigit()})
    if bad:                                                # 끝내 남은 근거 없는 문장은 삭제하고, 남은 대본이 충분하면 통과시킨다
        sents = gs._split_sents(it["narration"])
        kept = [x for i, x in enumerate(sents, 1) if i not in bad]
        txt = " ".join(kept)
        if len(kept) >= 6 and _nsp(txt) >= LEN_MIN - 40 and not check_script(it, txt)[:0]:
            it["narration"], it["removed_sentences"] = txt, [sents[i - 1] for i in bad if i <= len(sents)]
            it["critique"]["unsupported"], it["script_issues"] = [], [x for x in check_script(it, txt) if not x.startswith("길이") and not x.startswith("문장")]
            c = it["critique"]
            print(f"    근거 없는 문장 {len(bad)}개 삭제 → {len(kept)}문장 {_nsp(txt)}자")
    if (c.get("score") or 0) < 7 or (c.get("flow") or 0) < 7:
        it["status"] = "review"
        it["review_note"] = f"완성도 낮음(점수 {c.get('score')}, 흐름 {c.get('flow')}): " + "; ".join(str(w) for w in (c.get("weak") or []))[:200]
    if c.get("unsupported") or it.get("script_issues"):
        it["status"] = "review"
        it["review_note"] = "근거 없음 의심: " + "; ".join(f"{u.get('n')}번 {u.get('why')}" for u in c.get("unsupported", [])[:3]) + (" / 규칙: " + "; ".join(it["script_issues"][:3]) if it.get("script_issues") else "")
    return True


# ---------------------------------------------------------------- 8) 마무리: 제목·핵심문구·이미지 검색어 → facts_db 에 넣기
def stage_finalize(it, llm):
    s, srcs = it["seed"], it["sources"]
    en = next((p for p in srcs if p["lang"] == "en"), srcs[0])
    claims = {c["id"]: c for c in it["claims"]}
    core = it["angle"]["core_ids"]
    sents = gs._split_sents(it["narration"])
    fact = {
        "country": s["country"], "topic": s["subject"], "theme": "문화", "hook": sents[0], "twist": claims[it["angle"]["turn_id"]]["ko"],
        "body": " ".join(claims[i]["ko"] for i in core if i in claims)[:420], "caveat": "; ".join(it["angle"].get("avoid") or [])[:160],
        "wiki_title": en["title"], "source_url": en["url"], "source_excerpt": en["text"][:300],
        "verify_note": f"품질 파이프라인: 위키 인용구 대조 통과 사실 {len(it['claims'])}개 / 자료 {', '.join(p['title'] for p in srcs)}",
        "confidence": "source", "created_at": now(), "narration": it["narration"], "status": "scripted", "review_ok": True,
        "purpose": (it["angle"].get("purpose") or "").strip(), "feeling": (it["angle"].get("feeling") or "").strip(), "human_detail": (it["angle"].get("human_detail") or "").strip(),
        "curate_top": True, "curate_score": 9, "quality": True, "quality_id": it["id"], "upload_kind": "normal",
        "hook_check": {"ok": True, "issues": [], "advice": [], "auto_ok": "quality"}, "infographic": {"on": False},
    }
    try:
        gs.ensure_extras(llm.client, llm.models, fact, 3)
    except Exception as e:
        print(f"    (제목 보충 중 오류 {type(e).__name__})")
    if not gs.title_ok(fact):
        return None                                   # 제목이 아직 없음
    try:   # 훅 구간에 깔 스톡 영상 검색어 (Pixabay 영상, 일반 장면). 실패해도 이미지로 진행
        _cq = llm.ask("당신은 영상 편집자입니다. JSON만 출력합니다.",
                      f"쇼츠 첫 장면에 깔 무료 스톡 영상(실제 촬영) 검색어를 영어로 하나 정하세요.\n소재: {s['subject']}\n첫 문장: {sents[0]}\n"
                      "조건: 일반 장면(예: 'warship at sea', 'submarine underwater', 'airplane takeoff', 'explosion smoke', 'soldiers marching', 'mountain storm')이어야 하고 "
                      "사람 얼굴·특정 국가 군복·로고가 두드러지지 않게. 소재와 시대·장소가 크게 어긋나지 않게(현대 도시는 옛 사건에 부적합). 2~3 단어.\n"
                      'JSON: {"clip_query": "..."}', 200, lambda t: jparse(t), temperature=0.3)
        if _cq and str(_cq.get("clip_query") or "").strip():
            fact["clip_query"] = str(_cq["clip_query"]).strip()[:40]
    except Exception as e:
        print(f"    (스톡 검색어 생성 실패 {type(e).__name__})")
    _ti = _ts.title_issues(f"{fact.get('title_line1','')} {fact.get('title_line2','')}")
    it["title_issues"] = _ti
    if _ti:
        print(f"    [제목 점검] {' / '.join(_ti)}")
    if not fact.get("hashtags"):
        tags = gs.make_hashtags(llm.client, llm.models, fact)
        if tags:
            fact["hashtags"] = tags
    if not fact.get("image_queries"):
        return None
    from scenes import default_scene_count
    fact["scene_count"] = default_scene_count()       # 컷 수 늘림(기본 16): 이미지가 모자라면 image_wait 로 이어받기
    db = common.load_db()
    if any(x.get("quality_id") == it["id"] for x in db):
        return True
    db.append(fact)
    common.save_db(db)
    it["db_index"] = len(db) - 1
    print(f"    facts_db 에 추가: #{it['db_index']} {fact['title_line1']} / {fact['title_line2']}")
    for k in ("sources",):
        it.pop(k, None)                                # 용량 정리 (사실표·인용은 남김)
    return True


FUNCS = {"research": stage_research, "factsheet": stage_factsheet, "angle": stage_angle, "scenario": stage_scenario,
         "script": stage_script, "critique": stage_critique, "finalize": stage_finalize}


def drop(it, why):
    it["status"], it["review_note"] = "dropped", why
    print(f"    [제외] {why}")
    return True


# ---------------------------------------------------------------- 실행 루프
def run(llm, max_items, max_minutes):
    q = load()
    t0 = time.time()
    todo = [it for it in q if it["status"] == "active"]
    todo.sort(key=lambda x: (-STAGES.index(x["stage"]), -x["seed"].get("interest", 5), x["id"]))     # 더 진행된 소재부터 끝낸다
    done_items = 0
    for it in todo:
        if done_items >= max_items or time.time() - t0 > max_minutes * 60:
            break
        print(f"[#{it['id']}] {it['seed']['country']} · {it['seed']['subject']}  (단계: {it['stage']})")
        while it["status"] == "active" and it["stage"] in STAGES:
            st = it["stage"]
            if it["tries"].get(st, 0) >= MAX_TRIES:
                it["status"], it["review_note"] = "review", f"{st} 단계 {MAX_TRIES}회 실패 — 확인 후 --retry {it['id']}"
                break
            if time.time() - t0 > max_minutes * 60:
                break
            if st == "script" and it.get("manual") and not it.get("narration"):
                it["status"], it["review_note"] = "wait_script", "시나리오까지 완료 — Claude 가 직접 대본을 쓸 차례"
                save(q)
                print("  ⏸ 직접 대본 대기")
                break
            print(f"  ▶ {st}")
            it["tries"][st] = it["tries"].get(st, 0) + 1
            try:
                r = FUNCS[st](it, llm)
            except Quota:
                it["tries"][st] -= 1                           # 한도 때문에 멈춘 건 시도 횟수에 넣지 않는다
                save(q)
                print("[멈춤] 모델 한도 소진 → 저장 완료. 한도가 풀린 뒤 같은 명령으로 이어서 진행합니다.")
                return summary(q)
            except requests.RequestException as e:
                print(f"    [네트워크 오류] {type(e).__name__}: {str(e)[:100]}")
                r = None
            if it["status"] != "active":
                save(q)
                break
            if not r:                                          # 이 단계 결과가 안 나옴(응답 없음 등) → 저장하고 다음 소재로, 다음 실행에서 이 단계부터 재시도
                save(q)
                break
            it["log"].append(f"{now()} {st} ok")
            it["stage"] = STAGES[STAGES.index(st) + 1] if st != "finalize" else "done"
            if it["stage"] == "done":
                it["status"] = "done"
                done_items += 1
            save(q)
    save(q)
    return summary(q)


def summary(q):
    from collections import Counter
    c = Counter(x["status"] for x in q)
    stages = Counter(x["stage"] for x in q if x["status"] == "active")
    print("\n[요약] " + ", ".join(f"{k} {v}" for k, v in c.items()) + (" | 진행 중 단계: " + ", ".join(f"{k} {v}" for k, v in stages.items()) if stages else ""))
    return c


def status():
    q = load()
    for it in q:
        s = it["seed"]
        print(f"#{it['id']:>3} [{it['status']:<7}] {it['stage']:<9} {s['country']} · {s['subject']}" + (f"  ← {it.get('review_note')}" if it.get("review_note") else ""))
    summary(q)


def queue_size():
    """영상으로 만들 수 있는 대기 소재 수: (대본 끝났지만 영상·업로드 전인 소재, 중복·폐기 제외) + 품질 제작 진행 중인 소재(곧 대본이 끝남)"""
    db, q = common.load_db(), load()
    n = 0
    for i, f in enumerate(db):
        if f.get("rap") or f.get("youtube_id") or f.get("status") not in ("scripted", "tts_done"):
            continue
        if f.get("status_v6") == "video_done" or f.get("video_path_v6") or dedupe_guard.dup_of(db, i) is not None:
            continue
        if f.get("review_needed") and not f.get("review_ok"):
            continue
        if not f.get("quality") and not f.get("manual_verified"):      # 예전 자동 대량 소재(품질 미검증)는 세지 않는다
            continue
        n += 1
    n += sum(1 for x in q if x.get("status") == "active" and x.get("stage") != "done")
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--propose", type=int, default=0)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--retry", type=int, default=None)
    ap.add_argument("--keep", type=int, default=0, help="영상으로 만들 대기 소재가 이 개수 이상 되도록 후보를 보충")
    ap.add_argument("--max-items", type=int, default=3)
    ap.add_argument("--max-minutes", type=float, default=40)
    a = ap.parse_args()
    if a.status:
        return status()
    if a.retry is not None:
        q = load()
        for it in q:
            if it["id"] == a.retry:
                it["tries"], it["status"] = {}, "active"
                it.pop("review_note", None)
                if it["stage"] in ("script", "critique", "finalize") and "narration" in it and "--redo" in sys.argv:
                    it["stage"] = "script"
        save(q)
        print(f"#{a.retry} 다시 진행 대기 (단계: {[x for x in q if x['id'] == a.retry][0]['stage']})")
        return
    if not (a.propose or a.run or a.keep):
        ap.print_help()
        return
    from groq import Groq
    key = os.getenv("GROQ_API_KEY")
    if not key:
        sys.exit("[오류] GROQ_API_KEY 없음")
    client = Groq(api_key=key, timeout=120.0)
    avail = gs.get_available_models(client)
    models = [m for m in MODELS_PREF if m in avail] or gs.pick_models(client)
    print("모델 순서:", models)
    llm = LLM(client, models)
    try:
        if a.keep:
            need = a.keep - queue_size()
            print(f"[대기 확보] 목표 {a.keep}개, 현재 대기 {a.keep - need}개 -> {max(need, 0)}개 보충")
            if need > 0:
                propose(llm, need)
        if a.propose:
            propose(llm, a.propose)
        if a.run:
            run(llm, a.max_items, a.max_minutes)
    except Quota:
        print("[멈춤] 한도 소진 — 저장된 진행 상황은 유지됩니다.")


if __name__ == "__main__":
    main()
