# -*- coding: utf-8 -*-
"""소재의 제목 줄을 고치고(DB), 이미 올라간 영상이면 유튜브 제목도 바꾸고 썸네일을 다시 만든다.
  python fix_title.py --index 828 --line1 "소므 전투, 100만 사상자" [--line2 "기계화 전쟁의 파괴"]"""
import argparse, os, json
import generate_script as G


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--index", type=int, required=True); ap.add_argument("--line1", required=True); ap.add_argument("--line2", default="")
    a = ap.parse_args(); db = G.load_db()
    ids = [a.index] + [i for i, f in enumerate(db) if f.get("rap_of") == a.index]           # 랩 복제도 같이 (둘째 줄은 랩 문구 유지)
    yt = None
    for i in ids:
        f = db[i]; f["title_line1"] = a.line1
        if a.line2 and not f.get("rap"): f["title_line2"] = a.line2
        f["thumb_ok"] = False; f.pop("thumb_opts", None) if False else None
        if f.get("youtube_id"):
            if yt is None:
                from google.oauth2.credentials import Credentials
                from googleapiclient.discovery import build
                c = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token", client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])
                yt = build("youtube", "v3", credentials=c, cache_discovery=False)
            v = yt.videos().list(part="snippet", id=f["youtube_id"]).execute()["items"][0]; sn = v["snippet"]
            old = sn["title"]; ctry = f.get("country", "")
            new = " ".join(x for x in [ctry.split("(")[0].strip() if ctry and not f.get("rap") else "", a.line1, (a.line2 or f.get("title_line2", ""))] if x)
            sn["title"] = new[:100]
            yt.videos().update(part="snippet", body={"id": f["youtube_id"], "snippet": {k: sn[k] for k in ("title", "description", "categoryId") if k in sn} | {"tags": sn.get("tags", [])}}).execute()
            print(f"[{i}] 유튜브 제목: {old}  ->  {new[:100]}")
    G.save_db(db); print("DB 제목 수정:", ids)


if __name__ == "__main__":
    main()
