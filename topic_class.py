# -*- coding: utf-8 -*-
"""업로드한 영상을 소재 유형으로 분류하고 유형별 성과(조회·시청률)를 비교한다.

유형: 사건+숫자 / 사건 / 숫자만 / 풍습·음식 / 기타   (2026-11 채널 분석: 전쟁·분쟁·황당한 사건 + 숫자가 조회를 만든다)
사용: python topic_class.py [--discord]   → topic_class.md, topic_class.json 저장
대시보드(UI 현황)에서는 summarize(db) 를 불러 표로 보여준다. 조회수는 yt_stats.json(리포트 누적)의 영상별 최신 값."""
import argparse
import json
import os
import re
import statistics as st
from pathlib import Path

BASE = Path(__file__).resolve().parent
EVENT = re.compile(r"전쟁|전투|침공|상륙|작전|분쟁|갈등|영토|영유권|제국|함대|무적함대|해군|군사|사기|쿠데타|독립|혁명|처벌|세금|달러|밀수|암살|국경|해협|조약|협정|폭동|반란|스파이|독재|식민|무역|격돌|기록|위기|사건|대패|승리|항복|봉쇄|합병|양도|조정|사라진|멸종")
NUM = re.compile(r"\d|[백천만억]|[일이삼사오육칠팔구십]+\s?(년|명|개|척|km|킬로)")
SOFT = re.compile(r"음식|요리|차 |커피|축제|명절|의식|전통|결혼|인사|풍습|식사|빵|사탕|예절|의상|춤|노래|악기|애도|예배|제물|직물|염색|문화")
ORDER = ["사건+숫자", "사건", "숫자만", "풍습·음식", "기타"]


def classify(f):
    t = " ".join(str(f.get(k, "")) for k in ("topic", "hook", "title_line1", "title_line2"))
    ev, nu = bool(EVENT.search(t)), bool(NUM.search(t))
    if ev and nu: return "사건+숫자"
    if ev: return "사건"
    if SOFT.search(str(f.get("topic", ""))) and not nu: return "풍습·음식"
    if nu: return "숫자만"
    return "기타"


def _stats():
    p = BASE / "yt_stats.json"
    out = {}
    if p.exists():
        for snap in json.loads(p.read_text(encoding="utf-8")):
            for v in snap.get("videos", []):
                if v.get("id"):
                    out[v["id"]] = v
    return out


def rows(db):
    S = _stats()
    r = []
    for i, f in enumerate(db):
        vid = f.get("youtube_id")
        if not vid or f.get("rap") and False:
            continue
        s = S.get(vid)
        r.append({"idx": i, "class": classify(f), "country": f.get("country", ""), "title": str(f.get("title_line1") or f.get("topic", ""))[:30],
                  "views": int(float(s["views"])) if s else None, "pct": round(float(s.get("averageViewPercentage", 0))) if s else None})
    return r


def summarize(db):
    R = rows(db)
    out = []
    for c in ORDER:
        g = [x for x in R if x["class"] == c]
        vs = [x["views"] for x in g if x["views"] is not None]
        ps = [x["pct"] for x in g if x["pct"] is not None]
        out.append({"유형": c, "업로드": len(g), "조회 집계": len(vs), "조회 중앙값": int(st.median(vs)) if vs else None,
                    "조회 평균": round(st.mean(vs)) if vs else None, "1000회+": sum(v >= 1000 for v in vs),
                    "1000회+ 비율%": round(sum(v >= 1000 for v in vs) / len(vs) * 100) if vs else None,
                    "평균 시청%": round(st.mean(ps)) if ps else None})
    return out, R


def report(db):
    out, R = summarize(db)
    L = ["# 소재 유형별 성과 (업로드 영상)", "", "| 유형 | 업로드 | 조회 집계 | 중앙값 | 평균 | 1000회+ (비율) | 평균 시청% |", "|---|---|---|---|---|---|---|"]
    for o in out:
        L.append(f"| {o['유형']} | {o['업로드']} | {o['조회 집계']} | {o['조회 중앙값']} | {o['조회 평균']} | {o['1000회+']} ({o['1000회+ 비율%']}%) | {o['평균 시청%']} |")
    top = sorted([x for x in R if x["views"]], key=lambda x: -x["views"])[:10]
    L += ["", "## 조회 상위 10 (유형)"] + [f"- [{x['idx']}] {x['views']:,}회 · {x['class']} · {x['country']} {x['title']}" for x in top]
    mis = [x for x in R if x["views"] and x["views"] < 20 and x["class"] in ("사건+숫자", "사건")]
    if mis:
        L += ["", f"## 사건 유형인데 조회 20 미만 ({len(mis)}개) — 소재는 맞는데 제목·훅 점검 대상"] + [f"- [{x['idx']}] {x['views']}회 {x['country']} {x['title']}" for x in mis[:8]]
    L += ["", "※ 유형은 제목·훅·주제의 키워드로 자동 분류한 것이라 오차가 있습니다. 조회수는 yt_stats.json에 쌓인 최신 값 기준입니다."]
    return "\n".join(L), out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--discord", action="store_true")
    a = ap.parse_args()
    from common import load_db
    md, out = report(load_db())
    (BASE / "topic_class.md").write_text(md + "\n", encoding="utf-8")
    (BASE / "topic_class.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(md)
    url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if a.discord and url:
        from notify_discord import post_long
        post_long(url, "🧭 " + md)


if __name__ == "__main__":
    main()
