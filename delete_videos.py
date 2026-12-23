"""지정한 유튜브 영상 ID 삭제 (youtube 쓰기 권한 토큰 필요). 사용: python delete_videos.py ID1 ID2"""
import os, sys
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
c = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri="https://oauth2.googleapis.com/token",
                client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])
yt = build("youtube", "v3", credentials=c, cache_discovery=False)
for vid in sys.argv[1:]:
    try:
        it = yt.videos().list(part="snippet,status", id=vid).execute().get("items", [])
        if not it:
            print(vid, "이미 없음"); continue
        print(vid, it[0]["snippet"]["title"], it[0]["status"]["privacyStatus"])
        yt.videos().delete(id=vid).execute()
        print(vid, "삭제 완료")
    except Exception as e:
        print(vid, "삭제 실패:", type(e).__name__, str(e)[:200])
