# -*- coding: utf-8 -*-
"""이번 실행에서 영상이 0개일 때 '왜 0인지'를 디스코드로 알린다 (검수 보류/랩 복제/이미지 누락 등 원인별 개수)."""
import os
from pathlib import Path

from common import load_db


def main():
    db = load_db()
    hold, rap_wait, ready, need_script = [], [], [], 0
    for i, f in enumerate(db):
        st = f.get("status")
        if st == "verified" and len(str(f.get("narration") or "").strip()) < 60:
            need_script += 1
        if st not in ("scripted", "tts_done") or f.get("video_path_v6") or f.get("status_v6") == "video_done":
            continue
        if f.get("rap"):
            rap_wait.append(i)
        elif f.get("review_needed") and not f.get("review_ok"):
            hold.append(i)
        else:
            ready.append(i)
    vids = list(Path("videos").glob("*.mp4")) if Path("videos").exists() else []
    L = [f"ℹ️ **영상 제작 현황** (이번 실행 새 영상 {len(vids)}개)",
         f"· 제작 가능한 대본: {len(ready)}개 {ready[:8]}",
         f"· 검수 대기로 보류(대본 점검 미통과): {len(hold)}개 {hold[:12]}",
         f"· 랩 복제 소재(랩 전용 흐름에서만 제작): {len(rap_wait)}개 {rap_wait[:8]}",
         f"· 대본 생성 대기: {need_script}개"]
    if not vids and hold and not ready:
        L.append("👉 제작 가능한 대본이 없어 0개입니다. UI '검수'에서 보류 소재를 확인·승인하세요 (또는 culture-curate 의 ok 입력에 번호를 넣으면 보류가 풀림).")
    print("\n".join(L))
    url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if url and not vids:
        from notify_discord import post_long
        post_long(url, "\n".join(L))


if __name__ == "__main__":
    main()
