"""소재·제목 성과 점수 (실측: 11~12월 쇼츠 215개, 조회 700+ 47개 vs 150 미만 122개 비교).
- 잘된 소재: 전쟁·전투·제국, 사고·구조·생존 '사건 하나'(무기·경제 단독은 약함), 제목에 숫자/결과가 있고 단정형.
- 못된 소재: 축제·풍습·음식·호칭·제도 설명, 제목이 '~?'로 끝나는 질문형, 숫자 없음.
(조회 상위: 숫자 포함 53% / 하위 19%, 질문형 19% / 56%)"""
import re

_EVENT = r"전투|전쟁|작전|함대|상륙|제국|정복|침공|병사|군대|장군|폭격|항복|휴전|폭발|사고|추락|침몰|구조|구출|생존|탈출|조난|붕괴|불시착|여객기|참사|대탈주|습격|격추|해적|스파이|봉쇄"
_WEAPON_ONLY = r"핵|미사일|어뢰|폭탄|무기|전차|잠수함|전함|대포"  # 실측: 무기 단독 소재는 중앙값 56회(전쟁·사고 결합 시에만 강함)
_MONEY_ONLY = r"관세|튤립|화폐|가격|연봉|경제|금융|세금"  # 실측: 경제·돈 단독 소재 중앙값 13~72회
_SOFT = r"축제|풍습|풍속|명절|의례|의식|장례|결혼|음식|요리|전통|복장|호칭|예절|문화|제도|세금|관습|종교|언어|표지판|카스트|왕세자"
_NUM = r"\d|[이삼사오육칠팔구십백천만억]\s?(명|척|대|발|시간|일|년|킬로|미터|톤|달러|개|마리)"


def topic_score(seed: dict) -> int:
    """0~10. 소재(country/subject/korean_view)만 보고 계산 — 높을수록 사건형."""
    t = f"{seed.get('subject','')} {seed.get('korean_view','')}"
    s = 5
    s += 3 if re.search(_EVENT, t) else 0
    s -= 3 if re.search(_SOFT, t) and not re.search(_EVENT, t) else 0
    s -= 1 if re.search(_WEAPON_ONLY, t) and not re.search(_EVENT, t) else 0
    s -= 2 if re.search(_MONEY_ONLY, t) and not re.search(_EVENT, t) else 0
    s += 1 if re.search(_NUM, t) else 0
    return max(0, min(10, s))


def title_issues(title: str) -> list:
    """제목 훅 점검. 문제 목록(빈 목록이면 통과)."""
    t = (title or "").replace("\n", " ").strip()
    out = []
    if not re.search(_NUM, t):
        out.append("제목에 숫자(규모·시간·기록)가 없음")
    if t.endswith("?") or t.endswith("?!"):
        out.append("질문형 종결(실측: 상위 19%, 하위 56%) — 결과를 단정형으로")
    if re.search(_SOFT, t) and not re.search(_EVENT, t):
        out.append("풍습·제도 설명형 단어 — 사건/결과 중심으로")
    return out


RUBRIC = ("실측 성과 기준(최근 215개 쇼츠): 조회가 높았던 것은 전쟁·전투·제국과 사고·구조·생존 같은 '사건 하나'(무기나 경제·돈만 다룬 소재는 중앙값이 낮았음, 전투·사고와 결합될 때만 강함), "
          "제목에 숫자와 결과가 있는 단정형. 낮았던 것은 축제·풍습·음식·호칭·제도 설명과 '~?' 질문형 제목. "
          "소재는 첫 문장만 읽어도 무슨 일이 일어났는지 상상돼야 하고, 낯선 고유명사 대신 규모·시간·결과로 말해야 한다.")
