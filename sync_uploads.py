# -*- coding: utf-8 -*-
"""채널에 이미 올라간 영상(수동 업로드 포함)을 facts_db.json 의 '미업로드' 소재와 연결한다.

- 채널 업로드 목록(비공개 포함)을 읽어 제목/설명으로 소재를 찾고 youtube_id, youtube_privacy, uploaded_at 을 채운다.
- 확실한 것(설명에 훅 문장이 그대로 있거나 제목이 거의 같음)만 연결하고, 애매한 것은 목록으로만 보여준다.
- 이미 연결된 소재는 공개 상태(youtube_privacy)만 새로 고친다.
  python sync_uploads.py            # 연결하고 저장
  python sync_uploads.py --dry      # 보기만
필요: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (youtube.readonly 권한 포함)"""
import argparse
import difflib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB = Path("facts_db.json")
KST = timezone(timedelta(hours=9))


def n(s):
    return re.sub(r"[^0-9a-z가-힣]", "", str(s or "").lower())


def score(item, v):
    """(점수, 이유). 1.0 = 설명에 훅이 그대로 있음."""
    desc = n(v.get("description"))
    hook = n(item.get("hook"))
    if len(hook) >= 12 and hook[:40] in desc:
        return 1.0, "설명에 훅 일치"
    t1 = n((item.get("title_line1") or "") + (item.get("title_line2") or ""))
    yt = re.sub(r"^korea", "", n(v.get("title")))
    cands = [t1, n(item.get("topic")), n(item.get("title"))]
    best = max((difflib.SequenceMatcher(None, c, yt).ratio() for c in cands if c), default=0.0)
    return best, "제목 유사"


def match(db, vids, thr=0.75, margin=0.1):
    have = {f.get("youtube_id") for f in db if f.get("youtube_id")}
    free = [v for v in vids if v["id"] not in have]
    todo = [(i, f) for i, f in enumerate(db)       # 아직 연결 안 된 완성 소재 + 연결된 영상이 채널에서 사라진 소재(삭제 후 재업로드 등)
            if (not f.get("youtube_id") or f.get("yt_missing")) and (f.get("status_v6") == "video_done" or f.get("status") == "video_done")]
    pairs = []
    for i, f in todo:
        _israp = bool(f.get("rap"))
        pool_ = [v for v in free if ("랩" in v["title"]) == _israp]      # 랩 소재는 제목에 '랩'이 있는 영상만, 일반 소재는 없는 영상만
        sc = sorted(((score(f, v)[0], v) for v in pool_), key=lambda x: -x[0])
        if sc:
            pairs.append((sc[0][0], i, sc[0][1], sc[1][0] if len(sc) > 1 else 0.0))
    pairs.sort(key=lambda p: -p[0])
    used, ok, unsure = set(), [], []
    for s, i, v, second in pairs:
        if s >= thr and s - second >= margin and v["id"] not in used:
            used.add(v["id"])
            ok.append((i, v, s))
        elif s >= 0.5:
            unsure.append((i, v, s))
    return ok, unsure


def _day(iso):
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(KST).strftime("%Y-%m-%d")
    except ValueError:
        return ""


def refresh_linked(db, by_id):
    """이미 연결된 일반·랩 소재 전부: 공개 상태·예약·채널 제목·업로드 날짜·종류(일반/랩)를 채널 기준으로 맞춘다. 채널에 없으면 yt_missing 표시."""
    ch = 0
    for f in db:
        yid = f.get("youtube_id")
        if not yid:
            continue
        v = by_id.get(yid)
        new = {"upload_kind": "rap" if f.get("rap") else "normal"}
        if v:
            new.update(youtube_privacy=v["privacy"], youtube_publish_at=v.get("publishAt") or "", yt_title=v["title"][:100], yt_missing=False)
            d = _day(v["published"])
            if d: new["uploaded_at"] = d
        else:
            new["yt_missing"] = True
            if f.get("uploaded_at"): new["uploaded_at"] = str(f["uploaded_at"])[:10]
        for k, val in new.items():
            if f.get(k) != val:
                f[k] = val; ch += 1
    return ch


def build_ledger(db, vids, pls=None, pl_names=None):
    """원본 소재 1건당 한 줄: 일반 버전과 랩 버전의 업로드 기록 + 이상 징후 목록"""
    by_id = {v["id"]: v for v in vids}
    rows = {}
    def cell(f):
        return {"idx": None, "id": f["youtube_id"], "privacy": f.get("youtube_privacy", ""), "date": str(f.get("uploaded_at", ""))[:10], "views": f.get("yt_views"), "missing": bool(f.get("yt_missing"))}
    for i, f in enumerate(db):
        if not f.get("youtube_id"): continue
        o = f.get("rap_of") if f.get("rap") else i
        r = rows.setdefault(o, {"idx": o, "title": ""}); c = cell(f); c["idx"] = i
        r["rap" if f.get("rap") else "normal"] = c
    for o, r in rows.items():
        try: r["title"] = (db[o].get("title_line1", "") + " " + db[o].get("title_line2", "")).strip()
        except Exception: pass
    linked = {}
    for i, f in enumerate(db):
        if f.get("youtube_id"): linked.setdefault(f["youtube_id"], []).append(i)
    an = {
        "채널에 없는 연결(삭제됨)": [i for i, f in enumerate(db) if f.get("yt_missing")],
        "한 영상이 여러 소재에 연결": {k: v for k, v in linked.items() if len(v) > 1},
        "연결 안 된 채널 영상": [{"id": v["id"], "title": v["title"][:40], "privacy": v["privacy"]} for v in vids if v["id"] not in linked],
        "완성됐지만 업로드 기록 없음(일반)": sum(1 for f in db if not f.get("rap") and not f.get("youtube_id") and f.get("status") == "video_done"),
        "완성됐지만 업로드 기록 없음(랩)": [i for i, f in enumerate(db) if f.get("rap") and not f.get("youtube_id") and f.get("status") == "video_done"],
    }
    if pls is not None:
        names = pl_names or {}
        for kind, label in (("rap", "랩"), ("shorts", "일반")):
            nm = names.get(kind); mem = (pls.get(nm) or (None, set()))[1] if nm else set()
            miss = [i for i, f in enumerate(db) if f.get("youtube_id") and f.get("youtube_privacy") in ("public", "unlisted") and bool(f.get("rap")) == (kind == "rap") and f["youtube_id"] not in mem]
            an[f"공개 {label} 영상이 재생목록 '{nm}'에 없음"] = miss if nm in pls else ["재생목록 없음"]
    nrm = sum(1 for r in rows.values() if r.get("normal")); rap = sum(1 for r in rows.values() if r.get("rap")); both = sum(1 for r in rows.values() if r.get("normal") and r.get("rap"))
    priv = {}
    for f in db:
        if f.get("youtube_id"): priv[f.get("youtube_privacy") or "?"] = priv.get(f.get("youtube_privacy") or "?", 0) + 1
    return {"updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "channel_videos": len(vids), "normal": nrm, "rap": rap, "both": both, "privacy": priv,
            "rows": sorted(rows.values(), key=lambda r: r["idx"]), "anomalies": an}


def ledger_md(L):
    def c(x):
        if not x: return "—"
        return f"{x['date'][5:] or '?'} {x['privacy'] or '?'}{' ⚠삭제' if x.get('missing') else ''}" + (f" · {x['views']}회" if x.get('views') is not None else "")
    rows = sorted(L["rows"], key=lambda r: max((r.get("normal") or {}).get("date", ""), (r.get("rap") or {}).get("date", "")), reverse=True)
    a = L["anomalies"]
    o = [f"# 업로드 기록 ({L['updated']})", "", f"채널 영상 {L['channel_videos']}개 · 일반 업로드 {L['normal']}개 · 랩 업로드 {L['rap']}개 · 일반+랩 둘 다 {L['both']}개 · 공개상태 {L['privacy']}", "",
         "## 점검 필요", ""]
    for k, v in a.items():
        n_ = len(v) if not isinstance(v, int) else v
        o.append(f"- {k}: {n_}{'건' if n_ else ''}" + (f" → {str(v)[:160]}" if n_ and not isinstance(v, int) else ""))
    o += ["", "## 소재별 (최근 업로드순)", "", "| 번호 | 제목 | 일반 | 랩 |", "|---|---|---|---|"]
    for r in rows[:150]:
        o.append(f"| {r['idx']} | {r['title'][:28]} | {c(r.get('normal'))} | {c(r.get('rap'))} |")
    return "\n".join(o)


def playlist_members(yt):
    """{재생목록 제목: (id, {영상 id})} — 내 재생목록 전체"""
    out, tok = {}, None
    while True:
        r = yt.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=tok).execute()
        for p in r.get("items", []):
            ids, t2 = set(), None
            while True:
                q = yt.playlistItems().list(part="contentDetails", playlistId=p["id"], maxResults=50, pageToken=t2).execute()
                ids |= {x["contentDetails"]["videoId"] for x in q.get("items", [])}
                t2 = q.get("nextPageToken")
                if not t2: break
            out[p["snippet"]["title"].strip()] = (p["id"], ids)
        tok = r.get("nextPageToken")
        if not tok: break
    return out


def list_videos(yt):
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, tok = [], None
    while True:
        r = yt.playlistItems().list(part="contentDetails", playlistId=pl, maxResults=50, pageToken=tok).execute()
        ids += [x["contentDetails"]["videoId"] for x in r["items"]]
        tok = r.get("nextPageToken")
        if not tok:
            break
    out = []
    for k in range(0, len(ids), 50):
        r = yt.videos().list(part="snippet,status,statistics", id=",".join(ids[k:k + 50])).execute()
        for x in r["items"]:
            sn, st = x["snippet"], x["status"]
            out.append({"id": x["id"], "title": sn.get("title", ""), "description": sn.get("description", ""),
                        "published": sn.get("publishedAt", ""), "privacy": st.get("privacyStatus", ""),
                        "publishAt": st.get("publishAt", ""), "views": int((x.get("statistics") or {}).get("viewCount") or 0)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--discord", action="store_true")
    ap.add_argument("--fix-playlists", action="store_true", help="랩 공개 영상 중 랩 재생목록에 없는 것을 추가")
    a = ap.parse_args()
    for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"):
        if not os.environ.get(k):
            raise SystemExit(f"{k} 가 없습니다 (GitHub Secrets 확인)")
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    c = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token",
                    client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])
    yt = build("youtube", "v3", credentials=c, cache_discovery=False)
    vids = list_videos(yt)
    print(f"채널 영상 {len(vids)}개")
    try:                                   # 분석 API 는 1~2일 늦으므로, 방금 올린 영상은 Data API 조회수를 따로 저장
        import datetime as _dt
        cut = (_dt.datetime.utcnow() - _dt.timedelta(days=10)).strftime("%Y-%m-%d")
        rv = {v["id"]: {"title": v["title"][:40], "published": v["published"][:10], "privacy": v["privacy"], "views": v.get("views")}
              for v in vids if v["published"][:10] >= cut}
        Path("recent_views.json").write_text(json.dumps({"updated": _dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M"), "videos": rv}, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"  최근 조회수 저장 실패 {type(e).__name__}")
    db = json.loads(DB.read_text(encoding="utf-8"))
    by_id = {v["id"]: v for v in vids}

    changed = refresh_linked(db, by_id)
    ok, unsure = match(db, vids)
    for i, v, s in ok:
        f = db[i]
        if f.get("youtube_id") and f["youtube_id"] != v["id"]:
            f["prev_youtube_id"] = f["youtube_id"]          # 삭제 후 재업로드된 경우 이전 id 를 남김
        f["youtube_id"] = v["id"]; f["yt_missing"] = False
        f["youtube_privacy"] = v["privacy"]
        try:
            f["uploaded_at"] = datetime.fromisoformat(v["published"].replace("Z", "+00:00")).astimezone(KST).strftime("%Y-%m-%d")
        except ValueError:
            f["uploaded_at"] = ""
        f["uploaded_manually"] = True
        print(f"연결: [{i}] {f.get('country')} / {f.get('title_line1', '')} {f.get('title_line2', '')} -> {v['id']} ({v['privacy']}, 일치도 {s:.2f})")
    if unsure:
        print(f"\n애매해서 연결하지 않은 것 {len(unsure)}개 (직접 확인):")
        for i, v, s in unsure:
            print(f"  [{i}] {db[i].get('country')} / {db[i].get('title_line1', '')} {db[i].get('title_line2', '')} ?= {v['title'][:40]} ({v['id']}, {s:.2f})")
    left = sum(1 for f in db if not f.get("youtube_id") and (f.get("status_v6") == "video_done" or f.get("status") == "video_done"))
    print(f"\n연결 {len(ok)}개 · 공개상태 갱신 {changed}개 · 아직 연결 안 된 완성 소재 {left}개")
    refresh_linked(db, by_id)
    names = json.loads(Path("playlists.json").read_text(encoding="utf-8")) if Path("playlists.json").exists() else {}
    pls = playlist_members(yt)
    if a.fix_playlists:                       # 공개 영상이 해당 재생목록(랩=rap, 일반=shorts)에 빠져 있으면 추가
        import playlist as _p
        for kind in ("rap", "shorts"):
            nm = names.get(kind); mem = pls.get(nm) if nm else None
            if not mem: continue
            add = [f["youtube_id"] for f in db if f.get("youtube_id") and f.get("youtube_privacy") == "public" and bool(f.get("rap")) == (kind == "rap") and f["youtube_id"] not in mem[1]]
            if add:
                _p.add(yt, mem[0], add); mem[1].update(add); print(f"재생목록 '{nm}'에 {len(add)}개 추가: {add}")
    L = build_ledger(db, vids, pls, names); md = ledger_md(L)
    print("\n" + md[:3500])
    if not a.dry:
        DB.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        Path("upload_ledger.json").write_text(json.dumps(L, ensure_ascii=False, indent=1), encoding="utf-8"); Path("upload_ledger.md").write_text(md, encoding="utf-8")
    if a.discord and os.environ.get("DISCORD_WEBHOOK_URL"):
        an = L["anomalies"]
        msg = (f"📒 업로드 기록 동기화 — 채널 {L['channel_videos']}개 · 일반 {L['normal']} · 랩 {L['rap']} (둘 다 {L['both']})\n공개상태 {L['privacy']}\n"
               f"점검: 삭제된 연결 {len(an['채널에 없는 연결(삭제됨)'])} · 중복 연결 {len(an['한 영상이 여러 소재에 연결'])} · 미연결 채널영상 {len(an['연결 안 된 채널 영상'])} · 랩 완성 미업로드 {len(an['완성됐지만 업로드 기록 없음(랩)'])}")
        try:
            import requests
            requests.post(os.environ["DISCORD_WEBHOOK_URL"], json={"content": msg[:1900]}, timeout=20)
        except Exception as e:
            print("디스코드 실패:", e)


if __name__ == "__main__":
    main()
