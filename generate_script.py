import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from groq import Groq, RateLimitError

from common import split_sentences, strip_marks, pending_render
from scenes import scene_groups, default_scene_count
import crosscheck


DB_FILE = Path("facts_db.json")

# 우선순위가 높은 모델부터 사용합니다.
PREFERRED_MODELS = [
    "llama-3.1-8b-instant",
    "llama-3.3-70b-versatile",
    "llama-3.1-70b-versatile",
    "gemma2-9b-it",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",  # 120b의 하루 한도가 차면 대신 사용 (모델별로 한도가 따로 있음)
]

MAX_COMPLETION_TOKENS = 1200
REASONING_MODEL_TOKENS = 4000  # gpt-oss 계열은 추론 토큰이 포함되므로 넉넉하게


def completion_kwargs(model, max_tokens):
    """
    openai/gpt-oss-* 는 추론(reasoning) 모델이라 max_completion_tokens 안에
    '생각' 토큰이 함께 계산된다. 1200/100 토큰으로는 생각만 하다 끝나서
    content가 빈 문자열로 오므로, 추론 강도를 낮추고 토큰 한도를 늘린다.
    """
    if "gpt-oss" in model:
        return {
            "max_completion_tokens": max(max_tokens, REASONING_MODEL_TOKENS),
            "extra_body": {"reasoning_effort": "low"},
        }
    return {"max_completion_tokens": max_tokens}
DEFAULT_LIMIT = 15
MAX_RUN_SECONDS = 15 * 60  # 대본 생성 단계 최대 시간(초). 넘으면 남은 소재는 다음 실행으로
DEFAULT_DELAY = 1.5
DEFAULT_RETRIES = 5

# 30~50초 TTS용으로 너무 짧은 결과는 성공으로 인정하지 않습니다.
MIN_CHARS = 280
TARGET_MIN_CHARS = 350
TARGET_MAX_CHARS = 500
HARD_MAX_CHARS = 600     # 재시도가 모두 실패하면 이 길이까지는 마지막 후보를 그대로 사용

# 목표 길이(초): 환경변수 SCRIPT_TARGET_SEC 이 있으면 분량 기준을 거기에 맞춘다 (UI 2단계에서 지정). 없으면 아래 기본값.
def _rate_mult():
    m = re.match(r"\s*([+-]?\d+)", os.environ.get("TTS_RATE", ""))
    return 1.0 + (int(m.group(1)) / 100.0 if m else 0.0)


_SEC = os.environ.get("SCRIPT_TARGET_SEC", "").strip()   # UI에서 목표 초를 지정하면 고정 분량, 비우면 소재에 따라 유연
FLEX_LEN = not _SEC
if FLEX_LEN:   # 할 말이 적으면 핵심만 짧게(약 8초~), 알찬 소재는 1분 안팎까지
    MIN_CHARS, TARGET_MIN_CHARS, TARGET_MAX_CHARS, HARD_MAX_CHARS = 60, 100, 420, 500   # 2026-12 분석: 40초 미만이 도달 최고(100회 미만 6%), 50초 이상은 이탈↑ → 본문 약 350자(≈43초)까지가 기본
if _SEC.replace(".", "", 1).isdigit() and float(_SEC) > 0:
    _c = float(_SEC) * 6.7 * _rate_mult()  # 한국어 약 6.7자/초 × 속도(+22% → 실측 약 8.2자/초). 예전 8.0은 실제보다 길게(45초 목표 → 약 54초) 만들었다
    TARGET_MIN_CHARS = max(60, int(round(_c * 0.88, -1)))
    TARGET_MAX_CHARS = max(TARGET_MIN_CHARS + 20, int(round(_c * 1.12, -1)))
    MIN_CHARS = int(TARGET_MIN_CHARS * 0.8)
    HARD_MAX_CHARS = int(TARGET_MAX_CHARS * 1.2)


# ============================================================
# DB
# ============================================================

def load_db():
    if not DB_FILE.exists():
        raise FileNotFoundError(
            f"facts_db.json 파일을 찾을 수 없습니다:\n"
            f"{DB_FILE.resolve()}"
        )

    with DB_FILE.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_db(db):
    tmp_file = DB_FILE.with_suffix(".tmp")

    with tmp_file.open("w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

    tmp_file.replace(DB_FILE)


# ============================================================
# 모델
# ============================================================

def get_available_models(client):
    response = client.models.list()

    return sorted({
        model.id
        for model in response.data
        if getattr(model, "id", None)
    })


def pick_models(client, requested_model=None):
    available = get_available_models(client)

    if requested_model:
        if available and requested_model not in available:
            print(f"[오류] 지정한 모델을 사용할 수 없습니다: {requested_model}")
            print("\n사용 가능한 모델:")
            for model in available:
                print(f"  - {model}")
            sys.exit(1)

        return [requested_model]

    models = [m for m in PREFERRED_MODELS if m in available]

    if not models:
        print("[오류] 사용할 수 있는 지정 모델을 찾지 못했습니다.")
        print("\n현재 계정에서 확인된 모델:")
        for model in available:
            print(f"  - {model}")
        sys.exit(1)

    return models


# ============================================================
# 불량 대본 판정
# ============================================================

BAD_PATTERNS = [
    "제공해 주신 문화 상식 정보가 비어 있습니다",
    "제공해 주신 문화 상식 정보가 부족해",
    "제공해 주신 정보가 부족합니다",
    "제공해 주신 문화 상식 정보가 비어 있어",
    "제공해주신 내용에 국가와 주제만 있고",
    "제공해주신 정보가 부족합니다",
    "죄송합니다, 제공해 주신",
    "죄송합니다, 해당 영상에 사용할",
    "정확한 대본을 작성하기 어렵습니다",
    "정확한 스크립트를 작성하기 어렵습니다",
    "스크립트를 작성할 수 없습니다",
    "필요한 정보를 알려주시면",
    "주제와 내용, 출처를 알려주시면",
    "해당 정보를 채워 주시면",
]


def normalize_text(text):
    return re.sub(r"\s+", " ", text or "").strip()


def is_bad_narration(text):
    if not text:
        return True

    normalized = normalize_text(text)

    for pattern in BAD_PATTERNS:
        if pattern in normalized:
            return True

    # 기존에 생성된 너무 짧은 대본도 재생성 대상
    if len(normalized) < MIN_CHARS:
        return True

    return False


# ============================================================
# 프롬프트
# ============================================================

def build_prompt(fact):
    import style_profile as _sp
    import audience as _aud
    try:
        import curate as _cur
        _pb = _cur.playbook_text()
    except Exception:
        _pb = ""
    try:
        import story_craft as _sc
        _st = _sc.short_block()
    except Exception:
        _st = ""
    return _sp.apply(_build_prompt_base(fact), "script") + _aud.script_block(fact) + _pb + _hook_variant_block(fact) + _st


HOOK_B = """

[첫 문장 방식 B — 결론 먼저]
첫 문장은 제목을 되풀이하지 말고, 이 소재의 결론·반전·결과의 핵심을 한 문장으로 바로 말합니다(질문으로 열지 않음).
예) 제목이 "라오스 1인당 171킬로"라면, 첫 문장은 "라오스 사람은 하루에 찹쌀밥 470g, 한 끼에 한 공기 반을 먹습니다."처럼 결과를 먼저 말합니다.
이어지는 문장은 정보 줄기를 하나로 모으고, 문장은 짧게 끊습니다(한 문장 한 가지 사실). 자료에 없는 숫자·결론은 만들지 않습니다."""


def hook_variant(fact):
    """첫 문장 방식 A/B 시험. HOOK_AB=a|b|auto(기본: 소재 문자열 해시로 절반씩). 소재에 hook_variant 로 기록해 성과를 비교한다."""
    m = (os.environ.get("HOOK_AB") or "auto").strip().lower()
    if m in ("a", "b"): return m.upper()
    import hashlib
    h = hashlib.md5(str(fact.get("topic") or fact.get("title") or fact.get("fact") or "").encode("utf-8")).digest()[0]
    return "B" if h % 2 else "A"


def _hook_variant_block(fact):
    v = fact.get("hook_variant") or hook_variant(fact)
    fact["hook_variant"] = v
    return HOOK_B if v == "B" else ""


def _len_guide():
    if FLEX_LEN:
        return (f"할 말이 적은 소재는 억지로 늘리지 말고 핵심만 짧게(약 {MIN_CHARS}~200자, 몇 문장) 끝내도 됩니다. "
                f"보통은 260~350자(35~43초), 알찬 소재도 최대 {TARGET_MAX_CHARS}자(약 50초)를 넘기지 않습니다. 짧을수록 끝까지 보는 사람이 늘어납니다. 같은 말을 되풀이하거나 배경 설명을 늘리지 말고 사건의 핵심 → 반전 순서로 끝냅니다.")
    return f"전체 {TARGET_MIN_CHARS}~{TARGET_MAX_CHARS}자 사이를 목표로 합니다."


def _build_prompt_base(fact):
    LEN_GUIDE = _len_guide()
    country = fact.get("country", "")
    topic = fact.get("topic", "")
    hook = fact.get("hook", "")
    body = fact.get("body", "")
    twist = fact.get("twist", "")
    verify_note = fact.get("verify_note", "")
    caveat = fact.get("caveat", "")

    return f"""
당신은 한국어 유튜브 쇼츠 전문 대본 작가입니다.

아래의 '검증된 문화 상식 자료'만 사용하여
30~50초 분량의 쇼츠 내레이션을 작성하세요.

[국가]
{country}

[주제]
{topic}

[훅]
{hook}

[핵심 내용]
{body}

[반전/흥미로운 포인트]
{twist}

[이 사실의 한계]
{caveat}

[검증 메모]
{verify_note}

작성 규칙:

1. 반드시 한국어로 작성합니다.
2. 실제 유튜브 쇼츠에서 사람이 말하는 것처럼 자연스럽게 작성합니다.
3. 존댓말을 사용합니다.
4. 첫 문장(3초 안에 끝나는 한 문장)이 영상의 전부입니다. 구체적인 숫자·대비(A인데 B)·걸린 것(금지·처벌·돈·목숨·영토)을 드러내거나, 자료 속 구체적 상황을 묻는 질문("~하면 어떻게 될까요?")으로 시작합니다. "오늘은 ~를 알아보겠습니다" 같은 인사·진행 멘트는 쓰지 않습니다. 자료에 없는 사실은 만들지 않습니다.
   (이 채널 2026-11~12 성과 분석, 최근 88편: 첫 문장에 숫자(연도·규모·개수)가 있으면 조회 중앙값 약 300회(100회 미만 25%), 없으면 약 170회(100회 미만 40%). 질문으로 여는 첫 문장은 중앙값 207회, 단정문으로 여는 첫 문장은 334회였고 "!"로 끝나는 단정문이 가장 높았습니다. 그러므로 첫 문장은 질문("~궁금하시나요?", "~일까요?")으로 열지 말고, 대본에 있는 숫자 하나(연도나 규모)와 구체적 대상·결과를 넣은 단정문으로 여세요. 예) "돼지 한 마리를 쏜 뒤, 미국과 영국의 군대가 맞붙었습니다!" 자료에 없는 숫자는 만들지 않습니다.)
5. [핵심 내용]에 있는 사실을 설명합니다.
6. [반전/흥미로운 포인트]를 자연스럽게 포함합니다. 영상 중반(약 1/3 지점)에서 시청자가 떠나기 쉬우니, 그 지점에 "그런데"로 시작하는 두 번째 전환이나 새 정보를 한 번 넣어 계속 보게 만듭니다.
7. 제공된 자료에 없는 새로운 사실이나 숫자를 만들지 않습니다.
8. 법률, 벌금, 날짜, 수치 등은 제공된 자료에 있는 범위에서만 말합니다.
9. 자료의 내용을 단순히 복사하지 말고 쇼츠 내레이션처럼 자연스럽게 연결합니다.
10. 짧은 문장을 사용해 TTS로 읽기 좋게 만듭니다.
11. 분량은 소재의 알참에 따라 정합니다. {LEN_GUIDE}
12. 최소 {MIN_CHARS}자보다 짧게 작성하지 마세요. 분량을 채우려고 같은 말을 늘리지 않습니다.
13. 자료가 짧더라도 같은 말을 늘려 쓰지 말고, 제공된 사실의 다른 면을 새로운 궁금증으로 나누어 분량을 확보하세요.
14. 없는 사실을 추가해서 분량을 채우지 마세요.
15. 구독, 좋아요, 알림 설정, 댓글을 요청하는 말은 절대 넣지 않습니다. 마지막은 여운이 남는 한 문장이나 반전으로 끝내고, 가능하면 첫 문장의 궁금증과 이어지게 해서 다시 보고 싶게 만듭니다.
16. 제목, 번호, "내레이션:", "대본:" 같은 라벨은 출력하지 않습니다.
17. 대본만 출력합니다.
18. 정확성이 우선입니다. 과장하지 말고 차분하게 사실만 전달합니다. "모두", "항상", "절대", "불법", "유일", "세계 최대/최초" 같은 단정 표현을 쓰지 않고, "많은", "일부", "대체로" 등으로 범위를 한정하며 지역·대상을 밝힙니다. 일부의 관습을 나라 전체의 규칙처럼 말하지 말고, [이 사실의 한계]를 존중합니다.
19. 한계·단서는 "일부", "대체로", "~에서는" 같은 짧은 한정어로 문장 안에 녹입니다. 발을 빼는 별도의 면책·단서 문장은 쓰지 않습니다. 금지 예: "~일 수 있습니다/다를 수 있습니다/차이가 있을 수 있습니다"로 끝나는 마무리 문장, "~를 바탕으로 한 것이며", "시기·지역에 따라 다를 수 있습니다", "정확하지 않을 수 있습니다", "참고만 하세요". 확신 있게 사실을 전하고, 마지막은 여운이나 반전으로 끝냅니다.
21-1. 첫 두 문장 안에 나라 이름과 구체적 지명(섬·도시·조약 이름)을 한 번씩 소리 내어 말합니다. 자동 자막과 검색에 쓰이고, 지도·자막으로 보는 사람도 어디 이야기인지 바로 알 수 있습니다. 근거에 있는 이름만 씁니다.
21. 영토·국경·섬·나라 크기가 소재이고 근거(소재 본문)에 면적·거리·인구 숫자가 있으면, 첫 두 문장 안에 한국 기준 비교를 한 번 넣습니다(예: "남한 면적의 약 N배", "남한보다 조금 큰"). 이때 비교 숫자는 근거에 있는 면적만 쓰고 직접 계산해 지어내지 않습니다. 근거에 면적이 없으면 비교는 생략합니다. 영상 첫 화면은 지도라서 "여기" 같은 가리킴 표현도 자연스럽습니다.
20. 대본 중반 이후에 아래 세 가지 "물러서는·회피하는" 문장을 절대 넣지 않습니다. 사실을 확신 있게 말하고 끝까지 밀고 갑니다.
   (가) 되돌리기: 사실을 말한 뒤 "다만/물론/그렇다고 ~가 모두(전부·전체)인 것은 아닙니다", "~라는 뜻은 아닙니다"로 방금 한 말을 거두는 문장.
   (나) 범위·변동 면책: "지역/가정/나라/문화/사람/시기에 따라 다릅니다·다를 수 있습니다", "정확한 날짜·규모는 달라질 수 있습니다", "최신 수치와 차이가 있을 수 있습니다" 같은 문장.
   (다) 불확실·출처 면책: "단정하기 어렵습니다", "확실하지 않습니다", "~를 바탕으로 한 것이며", "~에서만 적용된다는 점을 기억해 주세요", "~는 아니라는 점을 기억해 주세요" 같은 문장.
   범위 한정(일부 지역·대상)은 그 사실을 처음 말할 때 문장 안에 짧게 한 번만 넣고 반복하지 않습니다. [이 사실의 한계]는 정확히 쓰기 위한 참고이지 문장으로 옮겨 말하는 것이 아닙니다. 마지막 문장은 면책이 아니라 여운이나 반전으로 끝냅니다.
   또한 "다른 지역은 다를 수 있습니다", "모든 곳이 그런 것은 아닙니다", "예외도 있습니다"처럼 물러서거나 회피하는 문장은 대본 어디에도, 특히 중반 이후에는 넣지 않습니다. 범위 한정(일부 지역·대상)은 처음 그 사실을 말할 때 한 번만 짧게 밝히고 반복하지 않습니다. [이 사실의 한계]는 내용을 정확히 쓰기 위한 참고이지 문장으로 옮겨 말하는 것이 아닙니다.

[이야기 구조 — 가장 중요합니다. 위 규칙과 충돌하면 이쪽을 따릅니다]
- 대본의 형식(첫 문장 훅, 제목 약속 지키기, 마무리)은 지키되, 풀어내는 방식은 획일적이면 안 됩니다. 매번 같은 틀로 쓰지 마세요.
- 먼저 이 소재가 건드리는 감정(경외·분노·통쾌·불안·웃음·뭉클·허탈·호기심 등)과 주 시청층(20~40대 남성)을 판단하고, 그 감정에 가장 잘 맞는 전개를 고릅니다. 예: 한 방 반전형 / 수수께끼 풀이형 / 점층 충격형 / 인물·사건 이야기형 / 대비·비교형 / 규칙·금지의 이유 파헤치기형 등. 소재에 맞으면 위 예에 없는 방식도 좋습니다.
- 시청자를 붙잡는 것은 정보가 아니라 "풀리지 않은 궁금증"입니다. 알찬 소재는 궁금증을 두세 번 열고 하나씩 풀면서 매번 새 정보를 주세요. 핵심 답을 앞에서 한꺼번에 설명해 버리면 더 볼 이유가 없습니다. 반대로 할 말이 적은 소재는 궁금증 하나를 던지고 핵심만 짧게 풀고 끝냅니다.
- 제목·썸네일의 약속을 지킵니다. 시청자는 [훅]에서 나온 제목·썸네일 문구를 보고 들어옵니다. 첫 문장은 그 제목이 던진 질문·약속과 같은 주제로 시작하고, 시청자가 기대한 답을 영상 안에서 차근차근 실제로 보여 줍니다(낚시·딴 이야기 금지). 알찬 소재는 답을 준 뒤에도 같은 소재의 다른 면·더 놀라운 사실을 이어서 보여 주어 기대한 것보다 더 얻어 간다는 느낌을 줍니다.
- 마지막 문장은 답과 짧은 감상·여운으로 끝내고, 첫 문장의 질문과 이어지게 해 다시 보고 싶게 만듭니다.
- 속도감: 문장마다 새 정보나 새 장면이 하나씩 들어가야 합니다. 배경 설명으로 시간을 끌거나 같은 말을 풀어 늘리지 말고 군더더기를 뺍니다. 분량이 모자라면 새로운 면을 추가하되, 자료에 없는 사실은 만들지 않습니다. 새 면이 없으면 짧게 끝내세요.

중요:
자료가 이미 제공되어 있으므로 절대로
"정보가 부족합니다"
"주제와 내용을 알려주세요"
"정확한 대본을 작성하기 어렵습니다"
같은 답변을 하지 마세요.
""".strip()


# ============================================================
# 응답 정리 및 품질 검사
# ============================================================

# 발을 빼는 듯한 면책·단서 문장 (시청자 거부감): 자동 생성 결과에서 이런 문장은 통째로 뺀다
HEDGE_RE = re.compile("|".join([
    # (1) 되돌리는 부정 문장: 사실을 말한 뒤 "다만/물론/그렇다고 ~가 모두·전부·전체인 것은 아닙니다"로 물러서기
    r"^(다만|단|물론|그렇다고(\s*해서)?)[,\s][^.!?]*(것|건|게|뜻|말|의미|이야기|얘기|전부|모두|전체|모든|전역|일반|전통|관습)[^.!?]*(아닙니다|아니에요|아니죠|않습니다|않아요|않죠|않다는|아니라는)\s*[.!?]?$",
    r"^(다만|단|물론|그렇다고)[,\s][^.!?]*(다를|달라질)\s*수\s*있",
    # (2) 범위·변동 면책: "지역/가정/나라/문화/사람에 따라 다릅니다·다를 수 있습니다·차이가 있습니다"
    r"(지역|가정|나라|국가|문화|공동체|세대|사람|지방자치단체|국가별)(과|와|이나|,|·|\s|도|별)*(마다|별로|에\s*따라)[^.!?]{0,30}(다릅니다|달라집니다|달라요|다를\s*수\s*있|달라질\s*수\s*있|다양합니다|차이(가|는)\s*(있을\s*수\s*)?있)",
    r"에\s*따라[^.!?]{0,30}(다를|달라질)\s*수\s*있(습니다|어요|죠)|차이가\s*있을\s*수\s*있|사실과\s*다를\s*수|정확하지\s*않을\s*수|변동\s*가능|추정치이므로",
    # (3) 출처·기준을 들며 발을 빼기
    r"바탕으로\s*한\s*것(이며|입니다|이니)|기록을\s*바탕으로|(위키백과|발췌문|자료)[^.!?]{0,20}근거로\s*한\s*것",
    # (4) 불확실·단정 불가 표시
    r"단정(해서는|하기|짓기|할\s*수)|확실하지\s*않|정확히\s*(알려져|밝혀지지)|전해질\s*뿐|일반화(하기|할\s*수|는)\s*(어렵|없|안)|전체를\s*대표하(지|는\s*것은)|한계가\s*있",
    # (5) 당부형 면책: "~에서만/주로/일부 ... 점을 기억해 주세요"
    r"(에서만|에만|주로|일부|차이|다를|다르다는|추정|기준|한정|국한|제한|아닙니다|아니라는|적용되는|해당되지|않는다는)[^.!?]*점(을|만)?,?\s*(꼭\s*)?(기억|유념)(해\s*주세요|하세요|해\s*보세요)",
    r"참고(만|용으로)?\s*(하세요|해\s*주세요|바랍니다)|예외(가|도)?\s*(있을|많|존재)",
]))


def _is_hedge(sentence):
    return bool(HEDGE_RE.search(sentence))


def strip_hedges(text):
    """HEDGE_RE 에 걸리는 문장을 빼고, 그러면 대본이 너무 짧아질 때만 원문을 그대로 둔다."""
    parts = re.split(r"(?<=[.!?。！？])\s+|\n+", text.strip())
    kept = [p for p in parts if p.strip() and not _is_hedge(p)]
    if len(kept) == len([p for p in parts if p.strip()]):
        return text
    out = " ".join(kept).strip()
    return out if len(normalize_text(out)) >= MIN_CHARS else text


def clean_narration(text):
    if not text:
        return ""

    text = text.strip()

    text = re.sub(
        r"^```(?:text|korean|ko)?\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\s*```$", "", text)

    text = re.sub(
        r"^(내레이션|나레이션|대본)\s*[:：]\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(r"\n{3,}", "\n\n", text)

    return strip_hedges(text.strip()).strip()


def validate_narration(text):
    """
    True = 정상 대본
    False = 재생성 필요
    """
    text = clean_narration(text)

    if not text:
        return False, "빈 대본"

    if is_bad_narration(text):
        normalized = normalize_text(text)

        if len(normalized) < MIN_CHARS:
            return False, f"너무 짧음 ({len(normalized)}자)"

        return False, "정보 부족/거절 응답"

    length = len(normalize_text(text))

    try:   # '~한다.' 체가 많은 딱딱한 대본은 다시 쓰게 한다 (존댓말 구어체가 아님)
        import ko_text as _kt
        if _kt.plain_ratio(text) >= 0.4:
            return False, "어투가 딱딱함 (~한다. 체)"
    except Exception:
        pass

    # 너무 긴 경우도 영상 길이가 늘어날 수 있으므로 재생성
    if length > TARGET_MAX_CHARS:
        return False, f"너무 김 ({length}자)"

    return True, f"{length}자"


# ============================================================
# 화면 상단 제목 2줄 (title_line1 / title_line2)
# ============================================================

TITLE_MAX_CHARS = 11  # 한 줄 10자 안팎(공백 포함)이어야 썸네일 글씨가 줄지 않음 (14자면 92pt 이하로 작아짐)


def purpose_block(fact, kind):
    p = str(fact.get("purpose") or "").strip()
    if not p:
        return ""
    extra = ""
    if fact.get("human_detail"):
        extra = f"\n핵심 장면: {fact['human_detail']}"
    if kind == "title":
        how = "제목은 이 목적에 답하는 구체적 사건·결과여야 합니다. 시청자가 제목을 보고 '이게 내가 궁금한 그것'이라고 느껴야 합니다."
    elif kind == "highlight":
        how = "핵심 문구는 이 목적을 풀어 주는 장면·숫자·단어를 우선 고릅니다."
    else:
        how = "이미지는 이 목적을 풀어 주는 장면(핵심 장면 포함)을 우선 보여 주도록 고릅니다."
    return f"\n[영상의 목적]\n{p}{extra}\n{how}\n"


def build_title_prompt(fact, narration):
    return f"""
당신은 한국어 유튜브 쇼츠 제목 작가입니다.
아래 자료를 바탕으로 화면 상단에 크게 들어갈 2줄 제목을 만드세요.

[국가]
{fact.get("country", "")}

[주제]
{fact.get("topic", "")}

[훅]
{fact.get("hook", "")}
{purpose_block(fact, 'title')}
[대본]
{narration}

규칙:
1. 정확히 2줄만 출력합니다.
2. 1줄은 상황이나 주제를 제시하고, 2줄은 궁금증을 만드는 결과나 반전을 씁니다.
3. 각 줄은 공백 포함 10자 이내로 아주 짧게 씁니다. 썸네일에서 글자가 클수록 눈에 띄기 때문에 짧은 핵심 단어 위주로 쓰고, 조사·꾸밈말은 뺍니다. (예: '기수 없는 말도 우승' → '주인 없는 말 우승')
4. 자료에 없는 사실이나 숫자를 만들지 않습니다.
5. 낚시성 과장 없이 자료 내용과 일치해야 합니다. "모두/항상/절대/불법/유일" 같은 단정은 대본이 정확히 그렇게 말할 때만 씁니다.
6. 제목은 반드시 한글로만 씁니다. 영어 알파벳은 쓰지 않습니다.
   국가명과 고유명사도 한국어 표기로 씁니다. (예: Uruguay → 우루과이)
   [주제]나 [훅]이 영어여도 자연스러운 한국어로 옮겨 씁니다.
7. 이모지, 따옴표, 마침표, 번호, 라벨 없이 두 줄의 텍스트만 출력합니다.
8. 물음표(?)를 절대 쓰지 않고 질문으로 끝내지 않습니다("~일까", "~했을까", "~왜" 금지). 대신 결과·반전을 단정형 명사구로 끝냅니다. (최근 분석: 물음표가 들어간 제목은 조회 중앙값 103회, 없는 제목은 337회로 3배 차이)
9. 대본에 실제로 나오는 숫자·기간(예: 141일, 300만 명) 중 가장 강한 것 하나를 1줄이나 2줄에 넣습니다. 장식용·어림 숫자는 쓰지 않습니다.
10. 대본이 정확히 그렇게 말할 때만 긴장 프레임("아무도 모르는", "금지", "절대 못", "~한 방법")을 씁니다. 대본에 근거가 없으면 쓰지 않습니다(규칙 5 우선).
11. 구체적인 사건·사물을 앞세웁니다. "놀라운", "충격" 같은 막연한 감정어는 쓰지 않습니다.
12. 대본에 나오는 나라·지명(섬, 도시, 조약 이름)이 있으면 그 이름을 1줄 앞쪽에 넣습니다(검색에 쓰이는 단어). 지명이 없으면 나라 이름을 앞에 둡니다.
13. 띄어쓰기를 정확히 지킵니다. 낱말을 붙여 쓴 조각("대만한단축제 빨간반바지는왜")이나 끝이 잘린 문장, 뜻이 모호한 줄임말 제목은 금지합니다. 읽자마자 "누가/무엇이 어떻게 됐다"가 이해되어야 합니다.
14. 소재에 갈등·결과가 있으면 그것을 앞세웁니다(전쟁·전투·몰수·패배·분쟁 등은 대본이 실제로 말할 때만). 사람들이 잘 아는 나라·세력(미국·영국·일본·프랑스·독일·러시아·중국 등)이 대본에 나오면 그 이름을 씁니다. 풍습·축제 소개처럼 보이지 않게, 구체적 사건이나 이상한 사실 한 가지를 제목으로 합니다.
15. 제목만 읽어도 "누가 무엇을 해서 어떤 결과가 났는지"가 보여야 합니다. 물건·제도·개념 이름만 던지는 제목(예: "닭 분쟁이 만든 관세", "구근 하나가 장인 연봉의 10배", "스웨덴 바사호 몇분 가라앉음")은 약합니다. 사건의 주어와 행위, 그리고 놀라운 결과를 함께 씁니다. 잘 나온 예: "연료 없이 활공한 여객기 / 김리 글라이더", "호주 군대가 에뮤와 전쟁 / 986마리", "독일 라이프치히 전투 / 56만 병사 집결". 약한 예를 고친 모양: "닭 때문에 미국이 / 트럭에 관세 25%", "첫 항해 1,300미터 만에 / 침몰한 전함".

출력 형식:
(1줄)
(2줄)
""".strip()


def is_korean_title(line):
    """한글이 있고 영문 알파벳이 없는 제목 줄인지 (숫자는 허용)."""
    return bool(re.search(r"[가-힣]", line)) and not re.search(r"[A-Za-z]", line)


def title_question(x):
    """물음표가 있거나 질문 어미로 끝나는 제목 줄인지 (최근 분석: 물음표 제목 조회 중앙값 103회 vs 337회)"""
    x = (x or "").strip()
    return "?" in x or "？" in x or bool(re.search(r"(일까|할까|했을까|됐을까|될까|인가|는가|을까|이유는|왜)$", x))


def title_truncated(x):
    """글자 수 제한에 걸려 끝이 잘린 제목('100만 사')인지: 12자 안팎이고 마지막 단어가 한 글자 조각이면 의심"""
    t = x.split()[-1] if x.split() else ""
    return bool(len(x.split()) >= 2 and len(x) >= 11 and len(t) == 1 and re.match(r"[가-힣]", t) and t not in "왜큰새한전몇꼴뜻땅곳값힘수별길말돈밥술집문불물산섬강꿈법벽빛책칼총탑팔해달밤눈입손발귀코뼈피비꽃쌀소개닭차바")


def _num_values(text):
    """글 속 숫자를 값으로: 100만 -> 1000000, 3백만 -> 3000000, 1,000,000 -> 1000000, 백만 -> 1000000, 2억 -> 200000000"""
    vals = set()
    t = text.replace(",", "")
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(천만|백만|만|억|천|백)?", t):
        n = float(m.group(1)); u = {"천만": 1e7, "백만": 1e6, "만": 1e4, "억": 1e8, "천": 1e3, "백": 1e2}.get(m.group(2) or "", 1)
        vals.add(round(n * u))
    for w, v in (("백만", 1e6), ("천만", 1e7), ("억", 1e8)):
        if re.search(r"(?<![\d가-힣])" + w, t): vals.add(round(v))
    return vals


def title_consistent(fact):
    """제목이 최종 대본과 맞는가: (1) 끝이 잘리지 않았나 (2) 제목의 큰 숫자(100 이상)가 대본에 나오는 숫자인가. 랩 소재는 원본 제목을 물려받으므로 통과."""
    if fact.get("rap"):
        return True
    narr = _num_values(fact.get("narration", ""))
    for k in ("title_line1", "title_line2"):
        l = fact.get(k) or ""
        if title_truncated(l):
            return False
        for v in _num_values(l):
            if v >= 100 and v not in narr and not (1900 <= v <= 2100 and str(v) in fact.get("narration", "")):
                return False
    return True


def parse_title(text):
    """모델 응답에서 2줄 제목을 뽑는다. 형식이 맞지 않으면 None."""
    if not text:
        return None

    lines = []
    for raw in text.strip().splitlines():
        line = re.sub(r"^\s*(\d+[.)]|[-*•]|\(?[12]줄\)?\s*[:：]?)\s*", "", raw)
        line = line.strip().strip("\"'“”‘’`").rstrip(".。").strip()
        if line:
            lines.append(line)

    if len(lines) != 2:
        return None
    if any(len(x) > TITLE_MAX_CHARS for x in lines):
        return None
    if any(title_question(x) for x in lines):
        return None  # 물음표·질문형 제목은 도달이 낮았다 → 재시도
    if any(title_truncated(x) for x in lines):
        return None
    if not all(is_korean_title(x) for x in lines):
        return None  # 영어가 섞이면 재시도
    return lines[0], lines[1]


def generate_title(client, models, fact, narration, retries=3):
    """제목 2줄 생성. 실패하면 None (build_video가 topic을 자동 분할해서 대체)."""
    prompt = build_title_prompt(fact, narration)

    for model in models:
        for attempt in range(1, retries + 1):
            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": "당신은 사실에 충실한 한국어 쇼츠 제목 작가입니다."},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.7,
                    **completion_kwargs(model, 100),
                )
                if not response.choices:
                    continue
                parsed = parse_title(response.choices[0].message.content)
                if parsed:
                    return parsed
            except RateLimitError as e:
                if attempt >= retries:
                    break
                time.sleep(get_retry_seconds(e, attempt))
            except Exception:
                if attempt >= retries:
                    break
                time.sleep(min(2.0 * attempt, 10.0))

    return None



# ============================================================
# 핵심 문구(highlights) / 이미지 검색어(image_queries)
# ============================================================

HL_MAX_CHARS = 16  # 프롬프트는 12자 이내를 요청하되 16자까지 허용


def extract_json(text):
    """응답에서 JSON(객체 또는 배열)을 뽑는다. 실패하면 None."""
    if not text:
        return None
    text = text.strip()
    for open_c, close_c in (("{", "}"), ("[", "]")):
        a, b = text.find(open_c), text.rfind(close_c)
        if a != -1 and b > a:
            try:
                return json.loads(text[a:b + 1])
            except json.JSONDecodeError:
                continue
    return None


def ask_models(client, models, system, prompt, tokens, retries, parse):
    """모델을 순서대로 시도해 parse(text)가 None이 아닌 첫 결과를 돌려준다."""
    for model in models:
        for attempt in range(1, retries + 1):
            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.7,
                    **completion_kwargs(model, tokens),
                )
                if not response.choices:
                    continue
                result = parse(response.choices[0].message.content or "")
                if result:
                    return result
            except RateLimitError as e:
                if attempt >= retries:
                    break
                time.sleep(get_retry_seconds(e, attempt))
            except Exception:
                if attempt >= retries:
                    break
                time.sleep(min(2.0 * attempt, 10.0))
    return None


def build_highlight_prompt(fact, narration):
    sents = split_sentences(narration)
    numbered = "\n".join(f"{i}. {x}" for i, x in enumerate(sents, 1))
    return f"""
당신은 한국어 유튜브 쇼츠의 화면 자막 디자이너입니다.
아래 대본을 읽고, 영상 화면에 크게 띄울 '핵심 문구'를 뽑으세요.

[국가] {fact.get("country", "")}
[주제] {fact.get("topic", "")}
{purpose_block(fact, 'highlight')}
[대본 - 문장 번호]
{numbered}

규칙:
1. 핵심 문구는 3~6개입니다. 대본 흐름 순서대로, 문장 번호(s)는 오름차순이며 같은 번호를 두 번 쓰지 않습니다.
2. 각 문구는 공백 포함 12자 이내로 짧게, 한글로만 씁니다. (영어 알파벳 금지, 숫자는 허용)
3. 대본 문장을 그대로 베끼지 말고, 시청자 눈에 박히는 단어나 짧은 구로 압축합니다.
4. 문구마다 가장 중요한 단어 하나를 *별표*로 감쌉니다. 예: 길에서 *사자* 키우면?
5. 대본에 없는 사실이나 숫자를 만들지 않습니다.
6. 아래 JSON만 출력합니다. 다른 설명은 쓰지 않습니다.

{{"highlights": [{{"s": 1, "text": "문구"}}, {{"s": 3, "text": "문구"}}]}}
""".strip()


def parse_highlights(text, n_sent):
    obj = extract_json(text)
    items = obj.get("highlights") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        return None

    found = {}
    for it in items:
        try:
            num = int(it.get("s"))
            raw = str(it.get("text", "")).strip()
        except (AttributeError, TypeError, ValueError):
            continue
        plain = strip_marks(raw)
        if not (1 <= num <= n_sent) or num in found:
            continue
        if not plain or len(plain) > HL_MAX_CHARS or not is_korean_title(plain):
            continue
        if raw.count("*") != 2:
            raw = raw.replace("*", "")  # 강조 표시가 어긋나면 표시만 제거
        found[num] = raw

    if len(found) < 3:
        return None
    return [{"s": n, "text": found[n]} for n in sorted(found)][:7]


def generate_highlights(client, models, fact, narration, retries=3):
    n = len(split_sentences(narration))
    if n < 3:
        return None
    return ask_models(
        client, models,
        "당신은 짧고 강렬한 한국어 자막을 만드는 편집자입니다.",
        build_highlight_prompt(fact, narration), 600, retries,
        lambda t: parse_highlights(t, n),
    )


def build_query_prompt(fact, narration):
    sents = split_sentences(narration)
    groups = scene_groups(sents, default_scene_count())
    hl = {h.get("s"): strip_marks(h.get("text", "")) for h in (fact.get("highlights") or []) if isinstance(h, dict)}
    blocks = []
    for k, (a, b) in enumerate(groups, start=1):
        text = " ".join(sents[a - 1:b])
        marks = [hl[n] for n in range(a, b + 1) if n in hl]
        line = f"Scene {k} (sentences {a}-{b}): {text}"
        if marks:
            line += f"\n   On-screen key phrase while this is read: {' / '.join(marks)}"
        blocks.append(line)
    subject = str(fact.get("verify_note") or fact.get("topic") or "").strip()
    return f"""
You pick stock photos for a short vertical video. The narration is split into scenes;
each scene's photo is shown WHILE that scene's sentences are being read, so the photo
must show what those sentences are about. Write one English search query per scene
for a free stock photo site (Pixabay).

[Country] {fact.get("country", "")}
[Topic] {fact.get("topic", "")}
[Main subject keywords] {subject}
{purpose_block(fact, 'image')}

{chr(10).join(blocks)}

Rules:
1. Exactly {len(groups)} queries, one per scene, in order. 2 to 5 words each, plain English.
2. Each query must describe something concrete that exists in a real photo
   (place, object, animal, food, activity). No abstract words like "freedom" or "culture".
3. The query must match what THAT scene's sentences say. If a scene has an on-screen key
   phrase, its query must name that key phrase's main subject literally.
4. Use the main subject (or the country/landmark) in at least 4 of the queries so the topic
   is recognizable in most scenes; vary the rest with related concrete things.
5. No people's names, brands, or things that need readable text (signs, posters).
6. Output only JSON: {{"queries": [{", ".join('"..."' for _ in groups)}]}}
""".strip()


def parse_queries(text, n=6):
    obj = extract_json(text)
    items = obj.get("queries") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        return None
    out = []
    for q in items:
        q = " ".join(str(q).split())
        if 3 <= len(q) <= 60 and re.fullmatch(r"[A-Za-z0-9 ,'\-]+", q):
            out.append(q)
    return out[:n] if len(out) >= n else None


def _query_mood(fact):
    try:
        import audience as _aud
        return _aud.image_block(fact)
    except Exception:
        return ""


def generate_queries(client, models, fact, narration, retries=3):
    return ask_models(
        client, models,
        "You are a careful photo editor. Output JSON only.",
        build_query_prompt(fact, narration) + _query_mood(fact), 600, retries,
        lambda t: parse_queries(t, len(scene_groups(split_sentences(narration), default_scene_count())) or 6),
    )


# ============================================================
# 사실 검수(과장/일반화 교정) 패스
# ============================================================

def build_factcheck_prompt(fact, narration):
    return f"""당신은 한국어 유튜브 쇼츠 대본의 엄격한 팩트체크 편집자입니다.
아래 글에서 과장, 지나친 일반화, 단정 표현, 자극적 표현, 사실과 다를 가능성이 있는 내용을 찾아 고치세요.

[국가] {fact.get("country", "")}
[주제] {fact.get("topic", "")}
[이 사실의 한계] {fact.get("caveat", "")}

[hook]
{fact.get("hook", "")}
[body]
{fact.get("body", "")}
[twist]
{fact.get("twist", "")}
[narration]
{narration}

찾을 것:
- 단정: 모든/누구나/항상/절대/불법/금지/유일/세계 최초·최대
- 일부 지역·업체·사람의 관습을 나라 전체의 규칙처럼 쓴 것
- 확인되지 않았거나 틀렸을 가능성이 있는 통계·금액·날짜·수치
- 근거보다 강한 주장, 고정관념, 낚시성 표현
- 사실이 아니라고 판단되는 내용

한정어(많은/일부/대체로)와 분명한 범위로 고치거나, 고칠 수 없으면 해당 내용을 삭제하세요.
문체(존댓말, 짧은 문장, 이모지 없음)와 분량({TARGET_MIN_CHARS}~{TARGET_MAX_CHARS}자)은 유지하고 구독/좋아요 요청은 넣지 마세요.
고칠 때 "~일 수 있습니다/다를 수 있습니다/~를 바탕으로 한 것이며" 같은 발을 빼는 면책·단서 문장을 새로 덧붙이지 마세요. 한정어는 문장 안에 짧게만 넣고, 근거가 약한 문장은 덧붙이지 말고 삭제하세요.
이미 정확하고 차분하면 원문을 그대로 두고 issues를 빈 배열로 두세요.

순수 JSON 객체만 출력:
{{"issues": ["고친 점 또는 여전히 불확실한 점을 한 줄씩"],
  "risk": "low, medium, high 중 하나 (원문에 사실 오류가 있었을 가능성)",
  "verifiability": "documented = 이 관습/사실이 실제로 존재하고 문서로 확인된다고 알고 있음, unverified = 존재 여부를 확인할 수 없음, fabricated = 지어낸 것 같거나 존재하지 않는다고 생각함. 솔직하게: 들어본 적 없으면 unverified",
  "hook": "...", "body": "...", "twist": "...", "narration": "..."}}"""


def parse_factcheck(text):
    data = extract_json(text)
    if not isinstance(data, dict) or not str(data.get("narration", "")).strip():
        return None
    return data


def factcheck_fact(client, models, fact, retries=3):
    """대본/설명(hook,body,twist)의 과장·일반화를 교정한다. 교정 내용은 fact_issues에 남긴다."""
    narration = fact.get("narration", "")
    data = ask_models(
        client, models,
        "당신은 꼼꼼한 팩트체크 편집자입니다. JSON만 출력합니다.",
        build_factcheck_prompt(fact, narration), 3000, retries, parse_factcheck,
    )
    fact["fact_checked"] = True
    if not data:
        print("  [사실 검수 실패] 검수 없이는 영상으로 만들지 않습니다 (소재 폐기).")
        fact["fact_risk"] = "unchecked"
        fact["fact_verifiability"] = "unchecked"
        fact["status"] = "rejected"
        fact["reject_reason"] = "사실 검수 실패"
        return True
    issues = [str(x).strip() for x in (data.get("issues") or []) if str(x).strip()]
    fact["fact_issues"] = issues
    fact["fact_risk"] = str(data.get("risk", "low")).strip().lower()
    fact["fact_verifiability"] = str(data.get("verifiability", "unverified")).strip().lower()
    new_narr = clean_narration(str(data.get("narration", "")))
    ok, why = validate_narration(new_narr)
    fact["fact_applied"] = False
    if issues and ok:
        fact["narration_original"] = narration
        fact["narration"] = new_narr
        fact["fact_applied"] = True
        for k in ("hook", "body", "twist"):
            v = str(data.get(k, "")).strip()
            if v:
                fact[k] = v
    # 근거가 불확실한 소재는 고쳐 쓰지 않고 폐기한다 (말투만 부드럽게 해도 지어낸 내용이면 소용없음)
    reason = None
    if fact["fact_verifiability"] != "documented":
        reason = f"확인 불가/조작 의심 ({fact['fact_verifiability']})"
    elif fact["fact_risk"] in ("medium", "high"):
        reason = f"사실 오류 위험 {fact['fact_risk']}"
    elif issues and not ok:
        reason = f"교정본이 기준에 안 맞아 적용 못 함 ({why})"
    print(f"  [사실 검수] 위험도 {fact['fact_risk']} / 확인도 {fact['fact_verifiability']} / 교정 {len(issues)}건 / 적용 {fact['fact_applied']}")
    for i in issues:
        print(f"    - {i}")
    if reason:
        fact["status"] = "rejected"
        fact["reject_reason"] = reason
        print(f"  [폐기] 이 소재는 영상으로 만들지 않습니다: {reason}")
    return True


def title_ok(fact):
    l1, l2 = fact.get("title_line1"), fact.get("title_line2")
    if fact.get("rap") or fact.get("title_user_edited"):
        q = False
    else:
        q = bool(l1 and l2 and (title_question(l1) or title_question(l2)))      # 물음표 제목은 다시 만든다
    return bool(l1 and l2 and is_korean_title(l1) and is_korean_title(l2)) and not q and title_consistent(fact)


_TAG_BAD_END = ("날", "지", "터", "때", "게", "서", "면", "데", "는", "은", "을", "를", "의", "에", "로", "도", "다", "요", "까", "고")


def make_hashtags(client, models, fact):
    """대본의 핵심 명사(인물·사건·장소·개념) 해시태그 4~5개. 실패하면 None"""
    narr = (fact.get("narration") or "")[:900]
    prompt = f"""유튜브 쇼츠 설명란에 붙일 해시태그를 만드세요.
소재: {fact.get('country', '')} / {fact.get('topic', '')}
대본: {narr}

규칙:
- 검색에 걸리는 명사·고유명사만 4~5개 (예: 카스트제도, 힌두교, 인도역사). 조사·어미·동사·형용사가 붙은 말("태어날", "정해지는") 금지.
- 각 태그는 띄어쓰기 없는 한 단어, 2~10자. 나라 이름과 "세계문화"·"쇼츠" 같은 일반어는 제외(따로 붙음).
- 대본에 실제로 나오는 인물·사건·장소·제도·개념 위주.
JSON만 출력: {{"tags": ["태그1", "태그2", ...]}}"""
    out = ask_models(client, models, "당신은 유튜브 SEO 담당입니다. JSON만 출력합니다.", prompt, 600, 2,
                     lambda t: (lambda m: json.loads(m.group(0)) if m else None)(re.search(r"\{.*\}", t or "", re.S)))
    if not isinstance(out, dict):
        return None
    res = []
    for t in out.get("tags") or []:
        t = re.sub(r"[^0-9A-Za-z가-힣]", "", str(t))
        if 2 <= len(t) <= 12 and not t.endswith(_TAG_BAD_END) and t not in res and t != str(fact.get("country", "")):
            res.append(t)
    return res[:5] or None


def ensure_extras(client, models, fact, retries=3):
    """제목 2줄 / 핵심 문구 / 이미지 검색어 중 없는 것만 만든다. 바뀐 게 있으면 True."""
    changed = False
    # AI 사실검수는 하지 않는다 (사실 확인은 사람이 직접 한다)
    narration = fact.get("narration", "")
    if crosscheck.enabled() and not fact.get("cross_checked") and fact.get("status") != "rejected":
        changed = crosscheck.cross_check(client, models, fact, fix=(clean_narration, validate_narration, (TARGET_MIN_CHARS, TARGET_MAX_CHARS))) or changed
        if fact.get("status") == "rejected":
            return True
    if not title_ok(fact):
        titles = generate_title(client, models, fact, narration, retries)
        if titles:
            fact["title_line1"], fact["title_line2"] = titles
            changed = True
            print(f"  [제목] {titles[0]} / {titles[1]}")
        else:
            print("  [제목 생성 실패] 영상 제작 시 topic을 자동 분할해서 사용합니다.")
    if fact.get("highlights") is None:  # 빈 리스트([])는 "표시 안 함"이라는 사용자의 선택
        hl = generate_highlights(client, models, fact, narration, retries)
        if hl:
            fact["highlights"] = hl
            changed = True
            print("  [핵심 문구] " + " / ".join(strip_marks(h["text"]) for h in hl))
        else:
            print("  [핵심 문구 생성 실패] 영상 제작 시 대본 문장을 짧게 줄여 대체합니다.")
    if not fact.get("image_queries"):
        qs = generate_queries(client, models, fact, narration, retries)
        if qs:
            fact["image_queries"] = qs
            fact["scene_count"] = default_scene_count()
            changed = True
            print("  [이미지 검색어] " + " | ".join(qs))
        else:
            print("  [이미지 검색어 생성 실패] 국가명으로 대체 검색합니다.")
    if not fact.get("hashtags") and narration.strip():
        try:
            ht = make_hashtags(client, models, fact)
            if ht:
                fact["hashtags"] = ht
                changed = True
                print("  [해시태그] " + " ".join("#" + x for x in ht))
        except Exception as e_:
            print(f"  [해시태그 건너뜀] {type(e_).__name__}: {e_}")
    if "infographic" not in fact and narration.strip() and os.environ.get("INFOGRAPHIC", "1") != "0":
        try:   # 대본에 수치·순서·비교 같은 구조가 있으면 인포그래픽 1개를 뽑아 둔다 (대본과 대조해 검증, 없으면 none)
            import infographic as _IG
            g_ = _IG.generate(client, models, narration)
            if g_ is not None:
                fact["infographic"] = _IG.info_json(g_)
                changed = True
                print("  [인포그래픽] " + (f"{_IG.KINDS[g_['kind']]} '{g_['title']}' {len(g_['rows'])}행 (문장 {g_['s']})" if not g_.get("none") else "만들 만한 구조 없음"))
        except Exception as e_:
            print(f"  [인포그래픽 건너뜀] {type(e_).__name__}: {e_}")
    return changed


def run_extras(client, models, db, limit, start, delay, retries):
    """이미 대본이 있는 소재 중 영상 대상(앞에서 limit개)의 빠진 항목을 보충한다."""
    targets = []
    for index, fact in pending_render(db, start):
        if is_bad_narration(fact.get("narration", "")):
            continue
        targets.append((index, fact))
        if len(targets) >= limit:
            break

    todo = [
        (i, f) for i, f in targets
        if not (title_ok(f) and f.get("highlights") is not None and f.get("image_queries") and f.get("hashtags"))
        or (crosscheck.enabled() and not f.get("cross_checked"))
    ]
    print(f"제목/핵심 문구/이미지 검색어 보충 대상: {len(todo)}개")
    for number, (index, fact) in enumerate(todo, start=1):
        print(f"[{number}/{len(todo)}] DB index={index} {fact.get('country', '')}")
        if ensure_extras(client, models, fact, retries):
            save_db(db)
        if delay > 0 and number < len(todo):
            time.sleep(delay)


def find_title_targets(db, limit):
    """대본은 있는데 제목 2줄이 아직 없는 항목."""
    targets = []
    for index, fact in enumerate(db):
        l1, l2 = fact.get("title_line1"), fact.get("title_line2")
        # 이미 한글 제목이 있으면 건너뜀 (영어가 섞인 기존 제목은 다시 생성)
        if l1 and l2 and is_korean_title(l1) and is_korean_title(l2):
            continue
        if is_bad_narration(fact.get("narration", "")):
            continue
        targets.append((index, fact))
        if len(targets) >= limit:
            break
    return targets


def run_titles_only(client, models, db, limit, delay, retries):
    targets = find_title_targets(db, limit)
    print(f"제목 생성 대상: {len(targets)}개")

    ok = 0
    for number, (db_index, fact) in enumerate(targets, start=1):
        print(f"[{number}/{len(targets)}] DB index={db_index} {fact.get('country', '')}")
        titles = generate_title(client, models, fact, fact.get("narration", ""), retries)
        if titles:
            fact["title_line1"], fact["title_line2"] = titles
            save_db(db)
            ok += 1
            print(f"  [완료] {titles[0]} / {titles[1]}")
        else:
            print("  [실패] 다음 실행에서 다시 시도합니다.")
        if delay > 0 and number < len(targets):
            time.sleep(delay)

    print(f"\n제목 생성 완료: {ok}/{len(targets)}")


# ============================================================
# Rate Limit
# ============================================================

def get_retry_seconds(error, attempt):
    message = str(error)

    patterns = [
        r"try again in\s+([\d.]+)s",
        r"retry.*?([\d.]+)s",
        r"after\s+([\d.]+)s",
    ]

    for pattern in patterns:
        match = re.search(pattern, message, flags=re.IGNORECASE)

        if match:
            try:
                return max(
                    2.0,
                    min(float(match.group(1)) + 1.0, 60.0)
                )
            except ValueError:
                pass

    return min(8.0 * (2 ** (attempt - 1)), 60.0)


# ============================================================
# 한 모델에서 대본 생성
# ============================================================

def generate_with_model(client, model, fact, retries):
    prompt = build_prompt(fact)
    best = None  # '너무 김'으로 거절됐지만 HARD_MAX_CHARS 이내인 마지막 후보

    for attempt in range(1, retries + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "당신은 사실에 충실한 한국어 "
                            "유튜브 쇼츠 대본 작가입니다."
                        ),
                    },
                    {
                        "role": "user",
                        "content": prompt,
                    },
                ],
                temperature=0.7,
                **completion_kwargs(model, MAX_COMPLETION_TOKENS),
            )

            if not response.choices:
                raise RuntimeError("모델 응답에 choices가 없습니다.")

            choice = response.choices[0]
            content = choice.message.content
            if not (content or "").strip():
                raise RuntimeError(f"빈 대본 (finish_reason={choice.finish_reason})")
            narration = clean_narration(content)

            valid, reason = validate_narration(narration)

            if valid:
                return narration, None

            if "너무 김" in reason and len(normalize_text(narration)) <= HARD_MAX_CHARS:
                best = narration

            raise RuntimeError(reason)

        except RateLimitError as e:
            if attempt >= retries:
                return None, "Rate Limit 재시도 초과"

            msg = str(e).lower()
            if "per day" in msg or "tpd" in msg or "rpd" in msg:
                # 하루 한도는 기다려도 안 풀리므로 바로 다음 모델로 넘어간다
                return None, "하루 한도 초과 (Groq 일일 토큰/요청 한도)"

            wait_seconds = get_retry_seconds(e, attempt)

            print(
                f"  [429] {model} → "
                f"{wait_seconds:.1f}초 대기 "
                f"({attempt}/{retries})"
            )
            time.sleep(wait_seconds)

        except Exception as e:
            if attempt >= retries:
                if best:
                    print(f"  [길이 초과 대본 사용] {len(normalize_text(best))}자 (재시도 모두 소진)")
                    return best, None
                return None, str(e)

            wait_seconds = min(3.0 * attempt, 15.0)

            print(
                f"  [재시도] {model} → {e} / "
                f"{wait_seconds:.1f}초 후 "
                f"({attempt}/{retries})"
            )
            time.sleep(wait_seconds)

    return None, "알 수 없는 오류"


# ============================================================
# 훅·유지력 점검 (생성 직후)
# ============================================================

_WEAK_OPEN = re.compile(r"^(오늘은|안녕|여러분)|(알아보겠습니다|알아볼까요|소개합니다|살펴보겠습니다)")
_HOOK_SIGNAL = re.compile(r"\d|[한두세네다섯여섯일곱여덟아홉열]\s?(번|명|개|곳|해|달|주|시간|분|년|가지|나라)|백|천|만|억|조|[가-힣]인데|하지만|그런데|그러나|반면|금지|처벌|벌금|징역|사형|전쟁|전투|영토|목숨|죽|잃|빼앗|막대|수십|수백|수천|단\s*한|유일|최초|최대|아무도|누구도|왜|어떻게|어떤|\?")


def _split_sents(text):
    return [x.strip() for x in re.split(r"(?<=[.!?。])\s+", (text or "").strip()) if x.strip()]


_HEDGE_RE = r"전해지는|전해집니다|알려져 있|것으로 보|묘사되|곤 합니다|추정|여겨집니다|경우가 있습니다"


def check_hook(narration):
    """자동 재작성을 일으키는 '확실한 문제'만 검사 (데이터상 성과와 무관한 형식 규칙은 advise_hook 으로 분리).
    (문제 목록, 문장수, 첫 문장) 반환"""
    sents = _split_sents(narration)
    issues = []
    if not sents:
        return ["빈 대본"], 0, ""
    first = sents[0]
    if _WEAK_OPEN.search(first):
        issues.append("첫 문장이 인사·'알아보겠습니다' 식 진행 멘트")
    if len(sents) < 2:
        issues.append("문장이 1개뿐")
    n = len(re.sub(r"\s+", "", narration))
    if n > TARGET_MAX_CHARS:
        issues.append(f"너무 김 ({n}자)")
    hedges = len(re.findall(_HEDGE_RE, narration))
    if hedges >= 2:
        issues.append(f"모호한 서술 {hedges}회(전해지는·묘사되곤·경우가 있습니다 등) — 구체적 사실로 바꿀 것")
    if re.search(r"구독|좋아요|알림|댓글", sents[-1]):
        issues.append("마지막이 구독·좋아요 요청")
    return issues, len(sents), first


def advise_hook(narration):
    """참고용 조언 (재작성하지 않음). 직접 검수·성과 데이터로 효과가 확인되지 않은 규칙"""
    sents = _split_sents(narration)
    if not sents:
        return []
    adv = []
    if not _HOOK_SIGNAL.search(sents[0]):
        adv.append("첫 문장에 숫자·대비·질문·걸린 것이 없음")
    if len(re.sub(r"\s+", "", sents[0])) > 55:
        adv.append("첫 문장이 김")
    if len(sents) >= 8:
        loops = sum(1 for x in sents[2:-1] if re.match(r"^(그런데|하지만|그런데도|문제는|더 놀라운|놀랍게도|반전은|그러나|그렇다면|그럼|과연|진짜|여기서 끝|하나 더|또 있|그뿐|더 이상한|이상한)", x))
        if loops < 2:
            adv.append(f"궁금증 전환 {loops}번 (알찬 소재라면 새 궁금증을 더 열 수 있음)")
    if len(sents) >= 6:
        mid = sents[max(1, int(len(sents) * 0.3)):int(len(sents) * 0.6) + 1]
        if not any(re.match(r"^(그런데|하지만|그런데도|문제는|더 놀라운|놀랍게도|반전은|그러나|그 이유|여기서)", x) for x in mid):
            adv.append("중반 전환·재훅 문장 없음")
    return adv


def fetch_source(fact, limit=3800):
    """위키백과 본문(앞부분)을 가져와 fact['source_text'] 에 캐시. 실패하면 빈 문자열"""
    if fact.get("source_text"):
        return fact["source_text"]
    title = fact.get("wiki_title")
    if not title:
        return ""
    try:
        import requests
        r = requests.get("https://en.wikipedia.org/w/api.php",
                         params={"action": "query", "prop": "extracts", "explaintext": 1, "titles": title,
                                 "format": "json", "redirects": 1},
                         headers={"User-Agent": "shorts-bot/1.0"}, timeout=20)
        pages = r.json().get("query", {}).get("pages", {})
        txt = (list(pages.values())[0].get("extract") or "").strip()
        txt = re.sub(r"\n{2,}", "\n", txt)[:limit]
        if txt:
            fact["source_text"] = txt
        return txt
    except Exception as e:
        print(f"  [근거점검] 위키 본문 가져오기 실패: {type(e).__name__}")
        return ""


def ground_check(client, models, fact, narration):
    """대본의 각 문장이 위키 본문·자료로 뒷받침되는지 AI가 대조. 근거 없거나 틀린/과장된 문장 목록을 돌려준다(없으면 [])"""
    if os.environ.get("GROUND_CHECK", "1") == "0":
        return []
    src = fetch_source(fact)
    mat = f"{fact.get('hook', '')} / {fact.get('body', '')} / {fact.get('twist', '')} / {fact.get('caveat', '')}"
    ref = (src + "\n[요약 자료] " + mat) if src else "[요약 자료] " + mat
    sents = _split_sents(narration)
    numbered = "\n".join(f"{i + 1}. {x}" for i, x in enumerate(sents))
    prompt = f"""아래 [본문]은 이 소재의 근거 자료입니다. 한국어 대본의 각 문장이 [본문]으로 뒷받침되는지 검사하세요.
문제로 분류할 것: (1) 본문에 없는 숫자·날짜·장소·범위·주장, (2) 본문과 모순되거나 과장된 표현(예: 귀족을 '국민'으로, 일부를 '전체'로), (3) 소재와 무관한 나라·사례 끼워넣기.
면책·감탄·연결 문장은 문제로 보지 않습니다. 확실한 문제만 고르세요.

[본문]
{ref}

[대본]
{numbered}

[제목 약속] {fact.get('title_line1', '')} {fact.get('title_line2', '') or fact.get('hook', '')}
추가로 구조도 판단하세요: 대본이 위 [제목 약속]과 다른 이야기를 하거나 약속한 답을 끝까지 보여 주지 않으면 promise_broken 을 true 로 하세요.
추가로: 대본이 핵심 답을 영상 앞 40% 안에 모두 설명해 버려 뒤가 늘어지면 early_reveal 을 true 로 하세요.
JSON만 출력: {{"problems": [{{"n": 문장번호, "why": "30자 이내 이유"}}], "early_reveal": false, "promise_broken": false}}  (문제가 없으면 빈 배열)"""
    out = ask_models(client, models, "당신은 사실 대조 검수자입니다. JSON만 출력합니다.", prompt, 1200, 2,
                     lambda t: (lambda m: json.loads(m.group(0)) if m else None)(re.search(r"\{.*\}", t or "", re.S)))
    if not isinstance(out, dict):
        return []
    res = []
    if out.get("promise_broken") is True:
        res.append("제목·썸네일이 약속한 내용을 대본이 지키지 않음(다른 이야기로 샘)")
    if out.get("early_reveal") is True:
        res.append("구조 — 핵심 답을 앞부분에서 다 설명해 뒤가 늘어짐(궁금증 유지 실패)")
    for p in out.get("problems") or []:
        try:
            n = int(p.get("n"))
            res.append(f"{n}번 문장 '{sents[n - 1][:30]}…' — {str(p.get('why', ''))[:40]}")
        except Exception:
            continue
    return res


def _playbook():
    try:
        import curate as _cur
        return _cur.playbook_text()
    except Exception:
        return ""


def _rewrite_prompt(fact, narration, issues):
    return f"""아래 쇼츠 대본을 시청 지속률이 높게 고쳐 쓰세요. 대본만 출력합니다.

[발견된 문제]
- """ + "\n- ".join(issues) + "\n\n" + f"""

[고치는 규칙]
- 사실과 숫자는 아래 [원래 대본]과 [자료] 안에서만 씁니다. 새 사실을 만들지 않습니다.
- 첫 문장은 한 문장, 40자 안팎. 구체적 숫자·대비·질문("~는 어떻게 될까요?")·걸린 것(금지/처벌/돈/목숨/영토) 중 하나로 바로 시작하고, 인사·"오늘은 ~알아보겠습니다"로 시작하지 않습니다.
- 분량은 소재에 맞게: {_len_guide()} 문장은 짧게, 존댓말. 문장마다 새 정보·새 장면이 하나씩 들어가 속도감이 있어야 한다.
- 제목·썸네일("{fact.get('title_line1', '')} {fact.get('title_line2', '')}")이 약속한 내용을 첫 문장부터 차근차근 지키고, 그 답을 준 뒤에도 같은 소재의 다른 면을 더 보여 준다(낚시·딴 이야기 금지).
- 구조는 획일적이지 않게: 소재가 건드리는 감정(경외·분노·통쾌·불안·웃음 등)에 맞는 전개를 고른다. 알찬 소재는 궁금증을 두세 번 열고 하나씩 풀며, 할 말이 적으면 핵심만 짧게 끝낸다. 핵심 답을 앞에서 한꺼번에 설명하지 않고, 마지막은 답 + 짧은 감상 한 문장.
- 마지막 문장은 첫 문장의 궁금증에 답하거나 여운을 남기며, 구독·좋아요 요청은 쓰지 않는다.
- 면책·되돌리기 문장("다를 수 있습니다", "~는 아닙니다")은 쓰지 않는다.

[자료]
{fact.get('hook', '')} / {fact.get('body', '')} / {fact.get('twist', '')}
{('[위키 본문 — 사실은 여기서만 가져오세요]' + chr(10) + fact.get('source_text', '')) if fact.get('source_text') else ''}

[원래 대본]
{narration}
""".strip() + _playbook()


def refine_script(client, models, fact, narration, max_rounds=2):
    """훅·유지력 점검 후 문제가 있으면 다시 쓰게 한다. 두 번 고쳐도 안 되면 fact['review_needed']=True (수동 검수 대기).
    반환: 최종 대본. 점검 결과는 fact['hook_check'] 에 저장."""
    if os.environ.get("HOOK_CHECK", "1") == "0":
        return narration
    cur = narration
    issues, n_s, first = check_hook(cur)
    gp = ground_check(client, models, fact, cur)
    if gp:
        issues = issues + ["근거 없음/틀림: " + g for g in gp]
    rounds = 0
    while issues and rounds < max_rounds:
        rounds += 1
        print(f"  [훅점검] 문제 {len(issues)}건 → 다시 쓰기 {rounds}/{max_rounds}: " + " / ".join(issues))
        cand = ask_models(client, models, "당신은 사실에 충실한 한국어 유튜브 쇼츠 대본 작가입니다.",
                          _rewrite_prompt(fact, cur, issues), MAX_COMPLETION_TOKENS, 2,
                          lambda t: clean_narration(t) or None)
        if not cand:
            break
        ok, reason = validate_narration(cand)
        if not ok:
            print(f"  [훅점검] 다시 쓴 대본 탈락: {reason}")
            continue
        new_issues, n_s2, first2 = check_hook(cand)
        gp2 = ground_check(client, models, fact, cand)
        if gp2:
            new_issues = new_issues + ["근거 없음/틀림: " + g for g in gp2]
        if len(new_issues) <= len(issues):   # 나빠지지 않을 때만 교체
            cur, issues, n_s, first = cand, new_issues, n_s2, first2
    fact["hook_check"] = {"ok": not issues, "issues": issues, "advice": advise_hook(cur), "rounds": rounds, "first": first, "sentences": n_s}
    if issues:
        fact["review_needed"] = True
        print(f"  [훅점검] 수동 검수 필요: " + " / ".join(issues))
    else:
        fact.pop("review_needed", None)
        print(f"  [훅점검] 통과 (첫 문장: {first})")
    return cur


# ============================================================
# 항목별 생성
# ============================================================

def generate_script(client, models, fact, retries):
    """
    모델을 순서대로 사용합니다.

    한 모델에서 계속 빈 응답/불량 응답이 나오면
    다음 모델로 전환합니다.
    """

    try:
        import audience as _aud
        if _aud.ensure_tags(client, models, fact):
            print(f"  [니즈] {_aud.label('need', fact.get('need'))} / {_aud.label('emotion', fact.get('emotion'))}")
    except Exception:
        pass

    for model_index, model in enumerate(models):
        print(f"  모델: {model}")

        narration, error = generate_with_model(
            client,
            model,
            fact,
            retries,
        )

        if narration:
            return narration, model

        print(f"  [모델 실패] {model}: {error}")

        if model_index + 1 < len(models):
            print("  → 다음 모델로 전환합니다.")

    return None, None


# ============================================================
# 처리 대상
# ============================================================

def find_targets(db, limit, start=0):
    targets = []

    from common import priority_order
    for index in priority_order(db, range(len(db))):
        fact = db[index]
        if index < start:          # start_index 이상만 (예전엔 무시되어 항상 가장 작은 번호부터 만들었음)
            continue
        if fact.get("status") != "verified":
            continue

        narration = fact.get("narration", "")

        # narration 없음 또는 잘못된/너무 짧은 기존 대본
        if is_bad_narration(narration):
            targets.append((index, fact))

        if len(targets) >= limit:
            break

    return targets


# ============================================================
# Main
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="문화 상식 Shorts 내레이션 생성기"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"최대 처리 개수 (기본값: {DEFAULT_LIMIT})",
    )

    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="특정 Groq 모델을 직접 지정",
    )

    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help=f"항목 사이 대기시간(초) (기본값: {DEFAULT_DELAY})",
    )

    parser.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"모델당 최대 재시도 횟수 (기본값: {DEFAULT_RETRIES})",
    )

    parser.add_argument(
        "--start",
        type=int,
        default=0,
        help="이 번호 이후의 소재만 보충 대상으로 삼음 (PC에서 만든 옛 소재 건너뛰기)",
    )

    parser.add_argument(
        "--extras-only",
        action="store_true",
        help="대본은 건드리지 않고 제목/핵심 문구/이미지 검색어만 보충",
    )

    parser.add_argument(
        "--index",
        type=int,
        default=None,
        help="--extras-only와 함께: 이 번호 소재 하나만 (영상이 이미 있어도) 빠진 제목/검색어를 보충",
    )

    parser.add_argument(
        "--regen-queries",
        action="store_true",
        help="--index와 함께: 기존 이미지 검색어를 지우고 대본 기준으로 새로 만듦",
    )

    parser.add_argument(
        "--titles-only",
        action="store_true",
        help="대본이 이미 있는 항목에 화면 상단 제목 2줄(title_line1/2)만 생성",
    )

    args = parser.parse_args()

    if args.limit < 1:
        print("[오류] --limit은 1 이상이어야 합니다.")
        sys.exit(1)

    if args.retries < 1:
        print("[오류] --retries는 1 이상이어야 합니다.")
        sys.exit(1)

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        print("[오류] GROQ_API_KEY 환경변수가 없습니다.")
        sys.exit(1)

    client = Groq(api_key=api_key, timeout=90.0)  # 응답 없는 연결에 무한 대기하지 않게

    try:
        models = pick_models(client, args.model)
    except Exception as e:
        print(f"[오류] 모델 선택 실패: {e}")
        sys.exit(1)

    db = load_db()

    if args.titles_only:
        run_titles_only(client, models, db, args.limit, args.delay, args.retries)
        return

    if args.extras_only and args.index is not None:
        if not (0 <= args.index < len(db)):
            print(f"[오류] --index {args.index} 범위 오류")
            sys.exit(1)
        fact = db[args.index]
        if args.regen_queries:
            fact.pop("image_queries", None)
        print(f"[{args.index}] {fact.get('country', '')}: 빠진 제목/검색어 보충")
        if ensure_extras(client, models, fact, args.retries):
            save_db(db)
        return

    if args.extras_only:
        run_extras(client, models, db, args.limit, args.start, args.delay, args.retries)
        return

    targets = find_targets(db, args.limit, args.start)

    print("=" * 70)
    print("문화 상식 Shorts 대본 생성기")
    print("=" * 70)
    print(f"사용 가능 모델 : {', '.join(models)}")
    print(f"전체 DB        : {len(db)}개")
    print(f"생성/재생성 대상 : {len(targets)}개")
    print(
        f"목표 분량      : {TARGET_MIN_CHARS}~{TARGET_MAX_CHARS}자 "
        f"(최소 통과 {MIN_CHARS}자)"
    )
    print(f"최대 출력 토큰 : {MAX_COMPLETION_TOKENS}")
    print("=" * 70)

    if not targets:
        print("\n생성/재생성할 대본이 없습니다.")
        run_extras(client, models, db, args.limit, args.start, args.delay, args.retries)
        return

    success_count = 0
    fail_count = 0

    started_at = time.time()
    for number, (db_index, fact) in enumerate(targets, start=1):
        if time.time() - started_at > MAX_RUN_SECONDS:
            print(f"\n[중단] 대본 생성이 {MAX_RUN_SECONDS // 60}분을 넘어 남은 소재는 다음 실행으로 미룹니다. "
                  "(Groq 한도/지연 가능성: console.groq.com 사용량 확인)")
            break
        country = fact.get("country", "")
        topic = fact.get("topic", "")

        print(
            f"\n[{number}/{len(targets)}] 재생성 "
            f"DB index={db_index}"
        )
        print(f"  국가 : {country}")
        print(f"  주제 : {topic}")

        narration, used_model = generate_script(
            client,
            models,
            fact,
            args.retries,
        )

        if narration:
            try:
                narration = refine_script(client, models, fact, narration)
            except Exception as e:
                print(f"  [훅점검] 건너뜀 ({type(e).__name__}: {e})")
            fact["narration"] = narration
            fact["status"] = "scripted"  # TTS 단계(generate_tts_v2.py)가 이 상태를 찾습니다.

            # 대본이 새로 바뀌었으므로 이전 제목/핵심 문구/검색어는 지우고 새로 만든다
            for key in ("title_line1", "title_line2", "highlights", "image_queries", "fact_checked", "fact_issues", "fact_risk", "fact_verifiability", "fact_applied", "reject_reason", "narration_original", "cross_checked", "cross_notes", "cross_verdict", "cross_model", "cross_sources"):
                fact.pop(key, None)
            ensure_extras(client, models, fact, args.retries)

            # 성공 즉시 저장
            save_db(db)

            success_count += 1

            print(
                f"  [완료] {len(normalize_text(narration))}자 "
                f"/ 모델: {used_model}"
            )
            print("  [저장] facts_db.json 즉시 저장 완료")

        else:
            fail_count += 1

            print("  [실패] 이번 항목은 저장하지 않았습니다.")
            print("  → 다음 실행에서 다시 생성 대상으로 잡힙니다.")

        if args.delay > 0 and number < len(targets):
            time.sleep(args.delay)

    run_extras(client, models, db, args.limit, args.start, args.delay, args.retries)

    print("\n" + "=" * 70)
    print("작업 완료")
    print("=" * 70)
    print(f"성공 : {success_count}")
    print(f"실패 : {fail_count}")
    print(f"DB   : {DB_FILE.resolve()}")
    print("=" * 70)


if __name__ == "__main__":
    main()
