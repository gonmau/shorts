# -*- coding: utf-8 -*-
"""롱폼 비공개 업로드: longform_out/longform_NNN.mp4 + .txt(제목+설명) + .png(썸네일) -> 유튜브(비공개). 기록은 longform_db.json 의 youtube_id.
이미 youtube_id 가 있는 롱폼은 건너뜀. 환경변수: YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN"""
import json
import re
import sys
from pathlib import Path

from googleapiclient.http import MediaFileUpload

import upload_to_youtube as U

BASE = Path(__file__).resolve().parent
OUT = BASE / "longform_out"
DB = BASE / "longform_db.json"


def main():
    db = json.loads(DB.read_text(encoding="utf-8")) if DB.exists() else []
    yt = None
    n = 0
    for mp4 in sorted(OUT.glob("longform_[0-9][0-9][0-9].mp4")):
        lf_id = int(re.search(r"(\d{3})", mp4.name).group(1))
        rec = next((r for r in db if r.get("id") == lf_id), None)
        txt = mp4.with_suffix(".txt")
        if rec is None or rec.get("youtube_id") or not txt.exists():
            continue
        parts = txt.read_text(encoding="utf-8").split("\n\n", 1)
        title, desc = parts[0].strip()[:100], (parts[1].strip() if len(parts) > 1 else "")
        tags = [t.lstrip("#") for t in re.findall(r"#\S+", desc)][:15]
        yt = yt or U.youtube()
        body = {"snippet": {"title": title, "description": desc[:4990], "categoryId": "27", "tags": tags},
                "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
        media = MediaFileUpload(str(mp4), mimetype="video/mp4", resumable=True, chunksize=8 * 1024 * 1024)
        try:
            res = yt.videos().insert(part="snippet,status", body=body, media_body=media).execute()
        except Exception as e:
            print(f"업로드 실패({str(e)[:150]}) -> containsSyntheticMedia 없이 재시도")
            body["status"].pop("containsSyntheticMedia", None)
            media = MediaFileUpload(str(mp4), mimetype="video/mp4", resumable=True, chunksize=8 * 1024 * 1024)
            res = yt.videos().insert(part="snippet,status", body=body, media_body=media).execute()
        rec["youtube_id"] = res["id"]
        print(f"롱폼 {lf_id} 비공개 업로드: https://youtu.be/{res['id']}")
        png = mp4.with_suffix(".png")
        if png.exists():
            try:
                yt.thumbnails().set(videoId=res["id"], media_body=MediaFileUpload(str(png), mimetype="image/png")).execute()
                print("  썸네일 설정")
            except Exception as e:
                print(f"  썸네일 실패: {str(e)[:150]}")
        n += 1
    DB.write_text(json.dumps(db, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"롱폼 업로드 {n}개")


if __name__ == "__main__":
    main()
