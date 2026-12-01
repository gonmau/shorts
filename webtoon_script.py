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
         "[규칙] " + " / ".join(b.get("rules", [])),
         "[개그 감성 - 요즘 공감툰 톤] " + (b.get("humor", {}).get("tone", "")) + " " + " / ".join(b.get("humor", {}).get("rules", [])), "[반복 개그(변주해서 쓰되 매번 같게 쓰지 말 것)] " + " / ".join(b.get("running_gags", []))]
    for lo in b.get("lore", []):
        if ep_no >= lo.get("reveal_at", 10 ** 9): L.append(f"[공개된 설정] {lo['text']}")
        elif ep_no >= lo.get("hint_at", 10 ** 9): L.append(f"[이번 화에 한 컷 정도 '암시'만 해도 되는 떡밥(사실 그대로 말하진 말 것)] {lo['text']}")
        elif not any("공개 금지" in x for x in L): L.append("[아직 공개 금지 설정이 있음: 두 캐릭터의 과거(두부가 가족이 된 계기 등)는 절대 설명하지 말 것]")
    return "\n".join(L)


def recent_log(n=5):
    try: d = json.loads(LOG.read_text(encoding="utf-8"))
    except Exception: return ""
    return "\n".join(f"- {x.get('ep')}화 {x.get('title', '')}: {x.get('summary', '')}" for x in d[-n:])


PLAN_PROMPT = """한국어 일상 코미디 웹툰 쇼츠(1화 {ncut})의 **웃음 설계**를 하세요. 대본이 아니라, 웃기고 마음이 남는 구조를 먼저 짜는 단계입니다.
{bible}
{log}
이번 소재: {topic}   (이번이 {ep_no}화)

좋은 코미디의 원칙(반드시 지킬 것):
- 구체적이어야 웃깁니다. '고민이다', '배고프다' 같은 일반적인 말 금지. 금액(예: 최소주문 18,000원에 1,000원 모자람), 시각, 메뉴, 숫자 계산, 앱 화면 등 **이 소재만의 디테일**을 쓸 것.
- 한 가지 '웃음 게임'을 정하고 3번 키워서(점점 더 말이 안 되게) 마지막에 뒤집습니다. 예: 합리화가 점점 커져서 3천원 아끼려다 3만원 씀.
- 곤이는 자기 논리가 완벽하다고 믿는 사람처럼 진지하게 틀립니다(진지할수록 웃김). 두부는 그걸 짧게 한 줄로 해체합니다.
- 웃음 뒤에 마음이 남아야 합니다. 마지막 컷은 두부의 한마디가 웃기면서도 곤이를 챙기는 마음이 살짝 보이는 '웃프'(웃기지만 짠함)로 끝낼 것. 설교·교훈 금지.
- 그림으로 웃길 것: 말만이 아니라 컷에서 보이는 개그(장바구니 금액이 점점 커짐, 두부가 폰을 앞발로 덮음 등)를 최소 2개.

출력 항목:
- joke_bank: 이 소재로 웃길 수 있는 아이디어 8개(과장된 합리화 / 숫자 계산 개그 / 시각 개그 / 두부의 팩트폭격 / 반복 개그 변주 / 반전 / 감정 한 방 등 유형 섞기). 각 한 줄.
- game: 이번 화의 웃음 게임 한 줄(예: "최소주문 금액을 맞추려고 점점 더 시킨다")
- escalation: 게임이 3단계로 커지는 구체적 장면 3개(각각 금액·메뉴 등 숫자 포함)
- twist: 마지막에 뒤집는 반전 + 두부의 마지막 한마디 후보 3개
- heart: 웃음 뒤에 남길 마음 한 줄(곤이의 외로움이나 두부의 은근한 챙김을 설명 없이 행동으로)
- beats: 컷마다 역할과 한 줄 내용(배열 길이 = 컷 수). 컷 수는 이야기에 필요한 만큼만: 가볍고 빠른 개그는 4~5컷, 보통은 6~8컷, 감정이나 전개가 크면 9~12컷도 좋습니다. 컷 수 자체가 웃음의 호흡입니다.
- callback: 반복 개그 또는 설정 중 이번 화에 변주해서 쓸 것 1개
JSON 하나만: {{"joke_bank":[],"game":"","escalation":[],"twist":"","heart":"","beats":[],"callback":""}}"""

GOLD = """[좋은 대본의 예시 - 톤(담백·건조·짧음)과 밀도만 참고하고 문장·소재를 베끼지 말 것. 소재: 새벽 배달]
컷1 narr "03:12" / think "배고픈 건 아니고. 그냥 입이 심심해."
컷2 narr "치킨 17,000원 / 최소주문 18,000원" / think "1,000원." (폰을 든 손 클로즈업)
컷3 think "콜라 하나만 넣으면 배달비 3천원 아끼는 거네." / tofu "…" (두부가 눈만 뜬 컷, 말 없음)
컷4 narr "장바구니 34,500원" / think "절약했다." (곤이는 뿌듯한 표정)
컷5 tofu "곤이야." / gon "응." / tofu "3천원 아끼려고 17,500원 더 썼어."
컷6 gon "…" (취소 버튼 위 손가락) / tofu "내 간식은 취소하지 마." / narr "03:41 도착: 고양이 간식 1개"
(웃음: 담담한 합리화와 숫자 대비 + 침묵 컷 → 마음: 두부가 곤이의 야식을 막아주는 방식)
"""


WRITE_PROMPT = """아래 웃음 설계대로 한국어 일상 코미디 웹툰 쇼츠 대본을 정확히 {n}컷으로 쓰세요. 웃기고 마음이 남아야 합니다.
{bible}
[웃음 설계]
{plan}
{gold}
{extra}
규칙:
- 컷마다 scene: **영어 한 문장**. 인물은 반드시 이름 Gon, Tofu 로 쓸 것(a man, the cat 같은 일반 명사 금지). 구도·행동·배경만, 글자·말풍선·유명인 금지, 침대·욕실·누운 자세·술·신체 묘사 금지). 주인공 외형 묘사는 쓰지 말 것(자동으로 붙음).
- who: 그 컷에 그려질 인물 키 목록 ["gon","tofu"]. 인물은 항상 머리(곤이는 삐죽한 검은 머리)가 보이는 정면·측면·중경으로 그릴 것. **뒷모습·후드를 쓴 모습·얼굴 가림은 금지**(머리 없는 후드로 그려짐). 얼굴 클로즈업은 줄이고 손에 든 폰, 냉장고, 장바구니 같은 소품과 중경을 섞을 것.
- lines: [{{"who":"gon|tofu|think|narr","text":""}}]. think=곤이의 속마음(구름 말풍선, 18~34자, 고민과 합리화를 구체적으로), gon/tofu=입 밖 대사(18자 이내, 반말 구어체), narr=시간·상황 자막(예: '오후 6시 반', '월요일 아침 7시 50분' — 소재에 맞는 시간). 컷당 1~3개.
- 곤이의 고민은 입 밖 대사가 아니라 think 로 보여주고, 컷이 진행될수록 합리화가 점점 커지다가 두부가 한 줄로 깨는 구조. think 는 전체에서 3개 이상.
- 시간대·장소는 이번 소재가 정한다(새벽이 아니면 새벽으로 쓰지 말 것). 첫 컷은 시간·장소가 바로 보이게, 마지막 컷은 두부의 한마디(gon/tofu 대사)로 끝낼 것. 같은 말·같은 말버릇을 컷마다 반복하지 말 것.
- 대사는 설명이 아니라 **구체적인 숫자·사물·행동**으로 웃길 것. "고민이다/어떡하지" 같은 막연한 말은 쓰지 말 것. 마지막 컷은 웃기면서 마음이 남게(교훈 금지).
- title: 25자 이내(호기심을 끄는 문구), hook: 첫 컷 위에 크게 보일 5~12자 문구.
JSON 하나만: {{"title":"","hook":"","cuts":[{{"scene":"","who":[],"lines":[{{"who":"","text":""}}]}}]}}"""

REVIEW_PROMPT = """당신은 웹툰 쇼츠 편집장입니다. 아래 대본을 평가표로 엄격하게 점검하세요.
{bible}
{log}
[소재] {topic}  (이번이 {ep_no}화)
[웃음 설계]
{plan}
[대본]
{script}

평가표(총 10점: 웃음 2·반전 2·마음 2·요즘 감성 2·캐릭터 1·구성 1). **엄격하게** 채점하세요: 평범하거나 일반적인 대사가 많으면 1점 이하, 그냥 무난한 대본은 6점 이하입니다.
1. 웃음: 웃음 게임이 3단계로 점점 커지고, 구체적 숫자·사물·행동으로 웃기는가. 말만 있고 그림으로 웃기는 장면이 없거나, '고민이다' 같은 막연한 대사는 감점
2. 반전과 펀치라인: 마지막 두부의 한마디가 앞 컷을 뒤집는가(예측 가능하거나 설명조·교훈조면 0점)
3. 마음: 웃음 뒤에 곤이의 외로움이나 두부의 챙김이 설명 없이 행동·상황으로 남는가(억지 감동이나 대놓고 설명하면 감점)
4. 요즘 감성: 담백·건조·짧은 대사인가, 침묵/말줄임 컷이 있는가, 자조가 가볍고 긍정적인가. 옛날 시트콤식 설명 대사·훈계·느낌표 남발·감정 직접 설명이면 0점
5. 캐릭터·설정: 곤이는 진지하게 틀리고 두부는 짧고 건조한가, 곤이 존댓말 금지, 공개 금지 설정 미설명, 소재와 무관하게 새벽·밤으로 몰지 않았는가, 지난 화와 같은 농담 반복 없음
6. 컷 구성·전달: 컷당 대사 길이, 첫 컷에서 상황이 바로 보이는가, 그림으로 그릴 수 있고(머리가 보이는 인물) 말이 되는 장면인가
issues 에는 "고칠 점"을 컷 번호와 함께 **대체 아이디어까지** 써 주세요(예: 3컷 'XX'를 'YY'처럼 숫자가 들어간 계산 개그로).
출력 JSON 하나만: {{"score":0,"issues":["고칠 점을 컷 번호와 함께 구체적으로"],"keep":["살릴 점"]}}"""

REVISE_PROMPT = """아래 대본을 점검 의견대로 고쳐 다시 쓰세요. 컷 수({n})와 JSON 형식은 그대로 두고, 잘된 점은 살리세요.
{bible}
[웃음 설계]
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
    auto = not n
    ncut = "컷 수는 이야기에 맞게 4~12컷 중에서 직접 정할 것" if auto else f"{n}컷"
    plan = _ask(ask, models, client, PLAN_PROMPT.format(ncut=ncut, bible=bible, log=log, topic=topic, ep_no=ep_no)) or {}
    if auto:                                          # 컷 수는 기획의 beats 길이로 정한다(4~12). 못 읽으면 6
        b = plan.get("beats") if isinstance(plan, dict) else None
        n = min(12, max(4, len(b))) if isinstance(b, list) and b else 6
        say(f"컷 수: {n}컷 (이야기에 맞춰 자동 결정)")
    plan_s = json.dumps(plan, ensure_ascii=False, indent=1)
    say("① 웃음 설계: " + str(plan.get("game", "")) + " | 반전: " + str(plan.get("twist", ""))[:80])
    extra = f"[작가 추가 지시] {notes}" if notes else ""
    d, fb = None, ""
    for _ in range(3):
        d = _ask(ask, models, client, WRITE_PROMPT.format(n=n, bible=bible, plan=plan_s, gold=GOLD, extra=extra + (f"\n[형식 문제] {fb}" if fb else "")))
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
