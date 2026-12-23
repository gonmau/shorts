"""외부 수요·경쟁 점검: 한국어 유튜브에서 소재를 검색해 상위 영상의 조회 규모를 본다.
  python demand_check.py test            # 잘된/못된 영상 20개로 점수 검증 (demand_test.md/json)
  python demand_check.py q "검색어" ...   # 임의 검색어
수요 지표: 상위 12개 영상 조회 중앙값(med), 최대(max), 10만+ 영상 수(big), 우리 채널 제외.
쿼터: 검색 1회 100 + 조회 1 단위 (일 한도 1만)."""
import json, os, re, statistics as st, sys


def services():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    c = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token",
                    client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])
    return build("youtube", "v3", credentials=c, cache_discovery=False)


def check(yt, query, own_channel=None, n=12):
    r = yt.search().list(q=query, part="snippet", type="video", maxResults=n, regionCode="KR", relevanceLanguage="ko").execute()
    items = [i for i in r.get("items", []) if i["snippet"].get("channelId") != own_channel]
    ids = [i["id"]["videoId"] for i in items]
    stats = {}
    if ids:
        for v in yt.videos().list(part="statistics,contentDetails", id=",".join(ids)).execute().get("items", []):
            stats[v["id"]] = int(v["statistics"].get("viewCount", 0))
    views = [stats.get(i, 0) for i in ids]
    chans = {i["snippet"]["channelTitle"] for i in items}
    return {"query": query, "total": r.get("pageInfo", {}).get("totalResults", 0), "n": len(views),
            "med": int(st.median(views)) if views else 0, "max": max(views) if views else 0,
            "big": sum(v >= 100000 for v in views), "chans": len(chans),
            "top": [(items[k]["snippet"]["title"][:40], views[k]) for k in range(min(3, len(items)))]}


def own_channel(yt):
    try:
        return yt.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    except Exception:
        return None


def main():
    yt = services(); me = own_channel(yt)
    if sys.argv[1] == "q":
        for q in sys.argv[2:]:
            print(json.dumps(check(yt, q, me), ensure_ascii=False))
        return
    d = json.load(open("yt_stats.json", encoding="utf-8")); seen = {}
    for r in d:
        for v in r["videos"]:
            if v.get("kind") == "short" and v.get("idx") and "랩" not in v["title"]:
                if v["id"] not in seen or v["views"] > seen[v["id"]]["views"]:
                    seen[v["id"]] = v
    vs = sorted(seen.values(), key=lambda v: -v["views"])
    pick = vs[:10] + [v for v in vs if v["views"] < 60][-10:]
    out = []
    for v in pick:
        q = re.sub(r"[·?!]", " ", v["title"])[:40]
        try:
            c = check(yt, q, me)
        except Exception as e:
            print("실패", q, str(e)[:120]); continue
        c.update(our_views=v["views"], title=v["title"], group="상위" if v["views"] >= 500 else "하위")
        out.append(c); print(c["group"], v["views"], c["med"], c["max"], c["big"], c["chans"], q)
    json.dump(out, open("demand_test.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    lines = ["# 외부 수요 점검 검증", "| 구분 | 우리 조회 | 외부 med | max | 10만+ | 채널수 | 제목 |", "|---|---|---|---|---|---|---|"]
    for c in out:
        lines.append(f"| {c['group']} | {c['our_views']} | {c['med']} | {c['max']} | {c['big']} | {c['chans']} | {c['title'][:30]} |")
    for g in ("상위", "하위"):
        l = [c for c in out if c["group"] == g]
        if l:
            lines.append(f"\n**{g}** n={len(l)} 외부 med 중앙값 {int(st.median(c['med'] for c in l))}, max 중앙값 {int(st.median(c['max'] for c in l))}, 10만+ 평균 {st.mean(c['big'] for c in l):.1f}, 채널수 평균 {st.mean(c['chans'] for c in l):.1f}")
    open("demand_test.md", "w", encoding="utf-8").write("\n".join(lines))


main()
