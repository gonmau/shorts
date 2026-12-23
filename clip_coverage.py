"""실제 영상 소스 커버리지 점검: 소재별로 Wikimedia Commons(라이선스 통과 영상)와 Internet Archive(퍼블릭 도메인 표기 영상)를 검색."""
import json, re, sys, time, requests
import commons

UA = {"User-Agent": "culture-shorts-bot/1.0 (https://github.com/gonmau/shorts)"}


def commons_videos(q):
    p = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrsearch": f"{q} filetype:video",
         "gsrlimit": 15, "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata"}
    r = requests.get(commons.API, params=p, headers=UA, timeout=30); r.raise_for_status()
    out = []
    for pg in ((r.json().get("query") or {}).get("pages") or {}).values():
        ii = (pg.get("imageinfo") or [{}])[0]
        lic = (ii.get("extmetadata") or {}).get("LicenseShortName", {}).get("value", "")
        if ii.get("mime", "").startswith(("video", "application/ogg")) and commons.license_ok(lic):
            out.append({"title": pg["title"], "license": lic, "dur": (ii.get("duration") or 0)})
    return out


def ia_videos(q):
    p = {"q": f'({q}) AND mediatype:movies AND (licenseurl:*publicdomain* OR collection:(prelinger OR nasa OR newsandpublicaffairs OR usnationalarchives OR us_gov OR militaryfilm))',
         "fl[]": ["identifier", "title", "collection", "licenseurl"], "rows": 10, "output": "json"}
    r = requests.get("https://archive.org/advancedsearch.php", params=p, headers=UA, timeout=40); r.raise_for_status()
    return [{"id": d["identifier"], "title": d.get("title"), "coll": d.get("collection")} for d in r.json()["response"]["docs"]]


def main():
    f = json.load(open("facts_db.json", encoding="utf-8"))
    seen, titles = set(), []
    for x in f:
        t = x.get("wiki_title")
        if x.get("quality") and t and t not in seen:
            seen.add(t); titles.append(t.replace("_", " "))
    titles = titles[-26:]
    rows = []
    for t in titles:
        q = re.sub(r"\(.*?\)", "", t).strip()
        try:
            c = commons_videos(q)
        except Exception as e:
            c = []; print("commons 실패", t, str(e)[:80])
        try:
            a = ia_videos(q)
        except Exception as e:
            a = []; print("IA 실패", t, str(e)[:80])
        rows.append({"topic": t, "commons": len(c), "ia": len(a), "c_ex": c[:2], "ia_ex": a[:2]})
        print(f"{t[:34]:34} commons={len(c):2} ia={len(a):2}", flush=True)
        time.sleep(1)
    json.dump(rows, open("clip_coverage.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n = len(rows)
    lines = [f"# 실제 영상 커버리지 ({n}개 소재)", f"- Commons 1개 이상: {sum(r['commons']>0 for r in rows)}/{n}", f"- IA 1개 이상: {sum(r['ia']>0 for r in rows)}/{n}",
             f"- 둘 중 하나: {sum((r['commons']>0 or r['ia']>0) for r in rows)}/{n}", "", "| 소재 | Commons | IA | 예시 |", "|---|---|---|---|"]
    for r in rows:
        ex = (r["c_ex"][0]["title"] if r["c_ex"] else (r["ia_ex"][0]["title"] if r["ia_ex"] else ""))
        lines.append(f"| {r['topic'][:30]} | {r['commons']} | {r['ia']} | {str(ex)[:50]} |")
    open("clip_coverage.md", "w", encoding="utf-8").write("\n".join(lines))


main()
