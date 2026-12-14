# -*- coding: utf-8 -*-
"""심층편 영어 병기: 챕터 제목 / 핵심 문구 / 용어 카드를 섹션에 넣는다 (화면에 한글 밑 작은 영어로 표시).
EN = {"titles": [챕터별 영어 제목], "kw": {"한글 핵심 문구": "English"}, "terms": {"한글 용어": ("English term", "English description")}}"""


def apply(S, EN):
    miss = []
    for i, s in enumerate(S, 1):
        t = EN.get("titles") or []
        if i - 1 < len(t) and t[i - 1]:
            s["title_en"] = t[i - 1]
        for k in s.get("keywords") or []:
            v = (EN.get("kw") or {}).get(k["text"])
            if v:
                k["en"] = v
            else:
                miss.append(k["text"])
        for t_ in s.get("terms") or []:
            v = (EN.get("terms") or {}).get(t_["term"])
            if v:
                t_["term_en"], t_["desc_en"] = v
            else:
                miss.append(t_["term"])
    if miss:
        print("영어 없음:", miss)
