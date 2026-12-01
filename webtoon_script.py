"""웹툰 쇼츠 시나리오: 세계관(bible) -> ① 기획(고민 구조) -> ② 대본 -> ③ 점검(평가표) -> ④ 보완(최대 2회).
 - 세계관은 characters.json 의 bible (인물 배경·성격·말투·규칙·떡밥). 떡밥(lore)은 회차(ep_no)에 맞춰 암시/공개된다.
 - series_log.json (있으면): 지난 화 요약 -> 같은 소재·농담 반복 방지, 연속성 유지."""
import json, os, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "series_log.json"
PASS = 8


def _ch():
    return json.loads((ROOT / "characters.json").read_text(encoding="utf-8"))


def _json(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m: return None
    try: return json.loads(m.group(0))
    except Exception: return None


def bible_text(ep_no=1):
    """프롬프트용 세계관 요약. 아직 공개 시점이 안 된 떡밥은 '절대 언급 금지', 암시할 회차면 '살짝 암시' 로 구분"""
    b = _ch().get("bible") or {}
    if not b: return ""
    g, t = b.get("gon", {}), b.get("tofu", {})
    L = [f"[세계관] {b.get('world', '')}",
         f"[곤이] {g.get('profile', '')} 성격: {g.get('personality', '')} 말투: {g.get('speech', '')} 버릇: {' / '.join(g.get('habits', []))} 약점: {g.get('weakness', '')}",
         f"[두부] {t.get('profile', '')} 성격: {t.get('personality', '')} 말투: {t.get('speech', '')} 버릇: {' / '.join(t.get('habits', []))}",
         f"[관계] {b.get('relationship', '')}", f"[모티프] {b.get('motif', '')}",
         "[규칙] " + " / ".join(b.get("rules", [])), "[반복 개그(변주해서 쓰되 매번 같게 쓰지 말 것)] " + " / ".join(b.get("running_gags", []))]
    for lo in b.get("lore", []):
        if ep_no >= lo.get("reveal_at", 10 ** 9): L.append(f"[공개된 설정] {lo['text']}")
        elif ep_no >= lo.get("hint_at", 10 ** 9): L.append(f"[이번 화에 한 컷 정도 '암시'만 해도 되는 떡밥(사실 그대로 말하진 말 것)] {lo['text']}")
        elif not any("공개 금지" in x for x in L): L.append("[아직 공개 금지 설정이 있음: 두 캐릭터의 과거(두부가 가족이 된 계기 등)는 절대 설명하지 말 것]")
    return "\n".join(L)


def recent_log(n=5):
    try: d = json.loads(LOG.read_text(encoding="utf-8"))
    except Exception: return ""
    return "\n".join(f"- {x.get('ep')}화 {x.get('title', '')}: {x.get('summary', '')}" for x in d[-n:])


PLAN_PROMPT = """한국어 일상 코미디 웹툰 쇼츠(1화 {n}컷)의 **기획안**을 쓰세요. 아직 대본이 아니라 구조입니다.
{bible}
{log}
이번 소재: {topic}   (이번이 {ep_no}화)

기획안에 담을 것:
- desire: 곤이가 지금 진짜 원하는 것(겉 욕구 + 속마음 한 줄)
- tension: 이 소재에서 곤이가 구체적으로 고민하는 지점 3가지(예: 메뉴 선택, 가격·쿠폰·최소주문, 시간, 다음 날의 후회, 건강, 외로움). 소재 상황의 **디테일**(시각·금액·메뉴·앱 화면 등)을 꼭 넣을 것.
- excuses: 곤이가 스스로를 설득하는 합리화 3단계(점점 그럴듯해지다 웃기게 선을 넘는 순서)
- twist: 마지막에 두부가 한 줄로 깨는 반전(팩트폭격 또는 은근한 챙김)
- beats: 컷 1~{n} 각각의 역할과 한 줄 내용 (1컷 상황 → 고민 심화 → 합리화 → 결정 직전 → 두부의 반전 …)
- callback: 반복 개그 또는 설정 중 이번 화에 변주해서 쓸 것 1개
JSON 하나만: {{"desire":"","tension":[],"excuses":[],"twist":"","beats":[],"callback":""}}"""

WRITE_PROMPT = """아래 기획안대로 한국어 일상 코미디 웹툰 쇼츠 대본을 정확히 {n}컷으로 쓰세요.
{bible}
[기획안]
{plan}
{extra}
규칙:
- 컷마다 scene: **영어 한 문장**. 인물은 반드시 이름 Gon, Tofu 로 쓸 것(a man, the cat 같은 일반 명사 금지). 구도·행동·배경만, 글자·말풍선·유명인 금지, 침대·욕실·누운 자세·술·신체 묘사 금지). 주인공 외형 묘사는 쓰지 말 것(자동으로 붙음).
- who: 그 컷에 그려질 인물 키 목록 ["gon","tofu"]. 인물은 항상 머리(곤이는 삐죽한 검은 머리)가 보이는 정면·측면·중경으로 그릴 것. **뒷모습·후드를 쓴 모습·얼굴 가림은 금지**(머리 없는 후드로 그려짐). 얼굴 클로즈업은 줄이고 손에 든 폰, 냉장고, 장바구니 같은 소품과 중경을 섞을 것.
- lines: [{{"who":"gon|tofu|think|narr","text":""}}]. think=곤이의 속마음(구름 말풍선, 18~34자, 고민과 합리화를 구체적으로), gon/tofu=입 밖 대사(18자 이내, 반말 구어체), narr=시간·상황 자막(예: '오후 6시 반', '월요일 아침 7시 50분' — 소재에 맞는 시간). 컷당 1~3개.
- 곤이의 고민은 입 밖 대사가 아니라 think 로 보여주고, 컷이 진행될수록 합리화가 점점 커지다가 두부가 한 줄로 깨는 구조. think 는 전체에서 3개 이상.
- 시간대·장소는 이번 소재가 정한다(새벽이 아니면 새벽으로 쓰지 말 것). 첫 컷은 시간·장소가 바로 보이게, 마지막 컷은 두부의 한마디(gon/tofu 대사)로 끝낼 것. 같은 말·같은 말버릇을 컷마다 반복하지 말 것.
- title: 25자 이내, hook: 첫 컷 위에 크게 보일 5~12자 문구.
JSON 하나만: {{"title":"","hook":"","cuts":[{{"scene":"","who":[],"lines":[{{"who":"","text":""}}]}}]}}"""

REVIEW_PROMPT = """당신은 웹툰 쇼츠 편집장입니다. 아래 대본을 평가표로 엄격하게 점검하세요.
{bible}
{log}
[소재] {topic}  (이번이 {ep_no}화)
[기획안]
{plan}
[대본]
{script}

평가표(항목별 0~2점, 합계 0~10):
1. 고민의 구체성: 소재 상황의 디테일(시각·메뉴·금액·쿠폰·후회 비용 등)이 있고, think 로 유혹→합리화→깨짐의 흐름이 보이는가
2. 웃음 구조: 앞 컷들이 복선이 되고 마지막 두부의 한마디가 반전/펀치라인으로 작동하는가(설명조·교훈조면 감점)
3. 캐릭터: 곤이·두부 말투·성격이 세계관과 일치하는가(곤이 존댓말 금지, 두부는 짧고 건조)
4. 설정 준수: 소재와 무관하게 새벽·밤 장면으로 몰아가지 않았는가, 공개 금지 설정을 설명하지 않았는가, 반복 개그를 변주했는가, 지난 화와 같은 농담·소재 반복이 없는가
5. 컷 구성·전달: 컷당 대사 길이, 첫 컷에서 상황이 바로 보이는가, 그림으로 그릴 수 있는 scene 인가(금지 소재 없음)
출력 JSON 하나만: {{"score":0,"issues":["고칠 점을 컷 번호와 함께 구체적으로"],"keep":["살릴 점"]}}"""

REVISE_PROMPT = """아래 대본을 점검 의견대로 고쳐 다시 쓰세요. 컷 수({n})와 JSON 형식은 그대로 두고, 잘된 점은 살리세요.
{bible}
[기획안]
{plan}
[현재 대본]
{script}
[점검 의견]
{issues}
[살릴 점]
{keep}
{extra}
JSON 하나만: {{"title":"","hook":"","cuts":[{{"scene":"","who":[],"lines":[{{"who":"","text":""}}]}}]}}"""


def _ask(ask, models, client, prompt, tokens=2500):
    return ask(client, models, "당신은 한국 숏폼 웹툰 작가이자 편집장입니다. 지시한 JSON만 출력합니다.", prompt, tokens, 2, _json)


def make_episode(topic, n, ep_no, client, models, ask, check, notes="", rounds=2, say=print):
    """기획 -> 대본 -> 점검 -> 보완. (episode dict, 점검 기록 list) 를 돌려준다. check(d,n)->문제문자열|None 은 형식 검증."""
    bible, log = bible_text(ep_no), recent_log()
    log = f"[지난 화 기록 - 같은 소재·농담 반복 금지]\n{log}" if log else ""
    plan = _ask(ask, models, client, PLAN_PROMPT.format(n=n, bible=bible, log=log, topic=topic, ep_no=ep_no)) or {}
    plan_s = json.dumps(plan, ensure_ascii=False, indent=1)
    say("① 기획: " + "; ".join(str(x) for x in (plan.get("tension") or [])[:3]))
    extra = f"[작가 추가 지시] {notes}" if notes else ""
    d, fb = None, ""
    for _ in range(3):
        d = _ask(ask, models, client, WRITE_PROMPT.format(n=n, bible=bible, plan=plan_s, extra=extra + (f"\n[형식 문제] {fb}" if fb else "")))
        fb = check(d, n)
        if d and not fb: break
    if d and fb:                                     # 3번 다 형식 문제(주로 대사 길이)면 버리지 말고 자동으로 다듬어서 진행
        try: fb = check(d, n, force=True)
        except TypeError: pass
        if not fb: say("대사 길이 문제를 자동으로 다듬어 진행")
    if not d or fb: raise RuntimeError(f"대본 생성 실패: {fb}")
    reviews, best = [], None
    for r in range(rounds + 1):
        rv = _ask(ask, models, client, REVIEW_PROMPT.format(bible=bible, log=log, topic=topic, ep_no=ep_no, plan=plan_s, script=json.dumps(d, ensure_ascii=False)), 1500) or {}
        try: sc = int(rv.get("score", 0))
        except Exception: sc = 0
        rv["score"] = sc; reviews.append({"round": r, **rv}); say(f"③ 점검 {r + 1}차: {sc}/10 · " + " | ".join(rv.get("issues", [])[:3]))
        if best is None or sc >= best[0]: best = (sc, json.loads(json.dumps(d)))
        if sc >= PASS or r == rounds: break
        nd = _ask(ask, models, client, REVISE_PROMPT.format(n=n, bible=bible, plan=plan_s, script=json.dumps(d, ensure_ascii=False), extra=extra,
                                                              issues="\n".join(f"- {x}" for x in rv.get("issues", [])), keep="\n".join(f"- {x}" for x in rv.get("keep", []))))
        f2 = check(nd, n)
        if nd and f2:
            try: f2 = check(nd, n, force=True)
            except TypeError: pass
        if nd and not f2: d = nd; say("④ 보완본으로 교체")
        else: say(f"④ 보완본 형식 문제로 이전 대본 유지: {f2}")
    d = best[1]; d["plan"] = plan; d["reviews"] = reviews; d["ep_no"] = ep_no
    return d, reviews


def revise_with_note(d, note, n, client, models, ask, check):
    """작가(사용자)의 지시로 대본을 다시 고친다. (예: '곤이가 더 구질구질하게', '3컷 대사 짧게')"""
    plan = json.dumps(d.get("plan") or {}, ensure_ascii=False, indent=1)
    cur = {k: d[k] for k in ("title", "hook", "cuts")}
    bible = bible_text(int(d.get("ep_no") or 1))
    nd = _ask(ask, models, client, REVISE_PROMPT.format(n=n, bible=bible, plan=plan, script=json.dumps(cur, ensure_ascii=False), issues=f"- (작가 지시) {note}", keep="- 지시와 무관한 컷은 최대한 유지", extra=""))
    fb = check(nd, n)
    if not nd or fb: raise RuntimeError(f"수정본 형식 문제: {fb}")
    return nd
