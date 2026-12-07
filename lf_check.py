# -*- coding: utf-8 -*-
"""롱폼 대본 연결성 자동 점검 (챕터 순서대로 읽으며 어색한 이음새를 찾는다).
 - 앞 챕터 끝 문장과 다음 챕터 첫 문장이 같은 말머리로 겹침 ("이번에는 술병입니다" + "이번에는 북극입니다")
 - 챕터가 질문으로 끝났는데 다음 챕터가 그 질문과 이어지지 않음 (질문이 허공에 뜸)
 - 마지막 챕터가 아닌데 이음 문장이 없음
 - '지난달/지난 9월' 같은 상대 날짜 (영상이 올라가는 시점에 틀려짐)
 - 소재 사이에 같은 문장 틀 반복
check(chapters) -> [(챕터번호, 문제 설명)]"""
import re

REL_DATE = re.compile(r"(지난|작년|올해 초|최근|얼마 전)\s?(\d{1,2}월|달|해|해에)?")
STOP = {"그리고", "하지만", "그런데", "그렇다면", "이번에는", "이제", "마지막은", "다음은"}


def _sents(t):
    return [x.strip() for x in re.split(r"(?<=[.!?。！？])\s+|\n+", str(t).strip()) if x.strip()]


def _head(s, n=2):
    return " ".join(s.split()[:n])


def check(chapters):
    out = []
    for i, c in enumerate(chapters):
        ss = _sents(c["narration"])
        last = ss[-1]
        nxt = _sents(chapters[i + 1]["narration"])[0] if i + 1 < len(chapters) else None
        if nxt:
            if _head(last) == _head(nxt) or _head(last, 1) == _head(nxt, 1) and _head(last, 1) in STOP:
                out.append((i + 1, f"끝 문장과 다음 챕터 첫 문장의 말머리가 같음: '{_head(last)}'"))
            if last.endswith("?") and not any(k in nxt for k in re.findall(r"[가-힣]{2,}", last)[:6]):
                out.append((i + 1, "질문으로 끝났는데 다음 챕터 첫 문장과 이어지지 않음"))
            if not re.search(r"(다음|이번|이제|마지막|그런데|하지만|그렇다면|무대|바다|섬|땅)", last):
                out.append((i + 1, "다음 소재로 넘어가는 이음 표현이 없음"))
        for s in ss:
            if REL_DATE.search(s) and not re.search(r"지난\s?\d{4}", s):
                out.append((i + 1, f"상대 날짜 표현: '{s[:30]}…'"))
        qn = sum(1 for s in ss if s.endswith("?"))
        if qn > 2:
            out.append((i + 1, f"질문이 {qn}개 (2개 이하 권장)"))
    heads = [_head(_sents(c["narration"])[0], 2) for c in chapters]
    if len(set(heads)) < len(heads) - 1:
        out.append((0, "여러 챕터가 같은 말머리로 시작함"))
    return out


if __name__ == "__main__":
    import lf_theme_territory as T
    for n, m in check(T.CHAPTERS):
        print(n, m)
