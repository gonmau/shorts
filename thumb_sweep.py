# -*- coding: utf-8 -*-
"""업로드된 영상 중 썸네일이 안 붙은(또는 확인 안 된) 영상을 찾아 다시 설정한다. 디스코드에 결과 보고.

대상: youtube_id 가 있고 thumb_ok 가 True 가 아닌 소재 중, 최근 --days 일 안에 올린 것 (기본 3일. --all 이면 전부, --indexes 로 지정도 가능)
사용: python thumb_sweep.py [--days 3] [--all] [--indexes 1,2] [--dry-run]"""
import argparse
import os
from datetime import datetime, timedelta, timezone

from common import load_db, save_db

KST = timezone(timedelta(hours=9))


def _recent(f, days):
    try:
        return datetime.fromisoformat(str(f.get("uploaded_at"))) >= datetime.now(KST) - timedelta(days=days)
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--indexes", default="")
    ap.add_argument("--max", type=int, default=30, help="한 번에 처리할 최대 개수 (API 쿼터 보호: 영상당 50)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    only = {int(x) for x in a.indexes.replace(" ", "").split(",") if x.isdigit()}
    db = load_db()
    todo = [i for i, f in enumerate(db) if f.get("youtube_id") and f.get("thumb_ok") is not True and f.get("status") != "rejected"
            and (i in only if only else (a.all or _recent(f, a.days)))]
    print(f"[썸네일 점검] 대상 {len(todo)}개 (최근 {a.days}일{'·전체' if a.all else ''})")
    ok, fail = [], []
    if todo and not a.dry_run:
        import thumb_guard as tg
        import upload_to_youtube as up
        yt = up.youtube()
        for i in todo[:a.max]:
            f = db[i]
            try:
                png = tg.ensure_png(i, f)
                good, why = tg.apply(yt, f["youtube_id"], png, tries=2, wait=30)
            except Exception as e:
                good, why = False, f"{type(e).__name__}: {str(e)[:150]}"
            f["thumb_ok"] = bool(good)
            if good:
                f.pop("thumb_err", None); ok.append(i)
            else:
                f["thumb_err"] = why; fail.append((i, why))
            print(f"  [{i}] {'적용' if good else '실패 ' + why}")
            if why.startswith("권한 없음"):
                print("  권한 문제는 모든 영상에 같으므로 중단합니다"); break
        save_db(db)
    url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if url and (ok or fail):
        from notify_discord import post_long
        L = [f"🖼 **썸네일 점검**: 대상 {len(todo)}개 · 적용 {len(ok)} · 실패 {len(fail)}"]
        L += [f"· 실패 `{i}` {why[:120]}" for i, why in fail[:8]]
        post_long(url, "\n".join(L))
    print(f"완료: 적용 {len(ok)} · 실패 {len(fail)}")


if __name__ == "__main__":
    main()
