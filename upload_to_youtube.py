# -*- coding: utf-8 -*-
"""완성된 영상을 유튜브에 '비공개(private)'로 업로드. 공개 전환은 YouTube Studio에서 직접,
또는 환경변수 PUBLISH_SLOTS(한국시간, 예: 07:00,19:30)를 주면 그 시각에 자동 공개되도록 예약(publishAt)합니다.
PUBLISH_SLOTS=off 이면 예약 없이 비공개로만 올립니다.

필요한 환경변수(GitHub Secrets): YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
"""
import argparse
import json
import dedupe_guard
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from common import load_db, youtube_meta, youtube_tags

DB = Path("facts_db.json")

def parse_slots(text):
    """'07:00,19:30' (한국시간) -> [(7, 0), (19, 30)]. 비었거나 off 면 예약 공개를 쓰지 않음(비공개로만 올림)."""
    out = []
    for t in str(text or "").replace(" ", "").split(","):
        if not t or t.lower() == "off":
            continue
        try:
            h, m = t.split(":")
            out.append((int(h), int(m)))
        except ValueError:
            print(f"예약 시각 형식 오류(무시): {t}")
    return sorted(out)


def next_slot(slots, used, now, kst):
    """지금부터 15분 이후의 가장 이른 빈 슬롯(한국시간)을 UTC ISO 문자열로. 이미 쓴 슬롯은 건너뜀."""
    for add in range(0, 8):
        day = (now + timedelta(days=add)).astimezone(kst).date()
        for h, m in slots:
            t = datetime(day.year, day.month, day.day, h, m, tzinfo=kst)
            iso = t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            if t > now + timedelta(minutes=15) and iso not in used:
                return iso
    return None


def youtube():
    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
    )  # scopes는 지정하지 않음: 토큰이 받은 권한 그대로 갱신 (없는 권한을 요청하면 영상 업로드까지 invalid_scope로 실패함)
    try:
        if os.environ.get("YT_THUMBNAIL", "on").lower() not in ("off", "0", "false"):
            import google.auth.transport.requests as _gr
            creds.refresh(_gr.Request())
            granted = set(getattr(creds, "granted_scopes", None) or [])
            if granted and "https://www.googleapis.com/auth/youtube.force-ssl" not in granted:
                print("  ⚠ 이 토큰에는 썸네일 권한(youtube.force-ssl)이 없습니다 → 영상은 올라가지만 썸네일은 실패합니다. get_refresh_token.py 로 토큰을 다시 받으세요.")
    except Exception as e:
        print(f"  (권한 확인 건너뜀: {str(e)[:120]})")
    return build("youtube", "v3", credentials=creds)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--daily-max", type=int, default=int(os.environ.get("DAILY_MAX", "20") or 20), help="하루(한국시간) 최대 업로드 수")
    ap.add_argument("--indexes", default="", help="이 DB 번호만 업로드 (쉼표, 예: 286,304). 지정하면 --limit 대신 이 목록을 씀")
    args = ap.parse_args()
    only = {int(x) for x in args.indexes.replace(" ", "").split(",") if x.strip().isdigit()}

    db = load_db()          # 옛 절대경로를 이 폴더 기준으로 바로잡아 읽는다
    yt = youtube()
    done = 0
    kst = timezone(timedelta(hours=9))
    today = datetime.now(kst).strftime("%Y-%m-%d")
    slots = parse_slots(os.environ.get("PUBLISH_SLOTS", ""))
    now = datetime.now(kst)
    used = {str(f.get("publish_at")) for f in db if f.get("publish_at")}
    already = sum(1 for f in db if str(f.get("uploaded_at", "")).startswith(today))
    room = max(0, args.daily_max - already)
    print(f"오늘 업로드 {already}개 / 상한 {args.daily_max}개 -> 추가 가능 {room}개")
    limit = min(len(only) if only else args.limit, room)
    for _n, item in enumerate(db):
        if only and _n not in only:
            continue
        if done >= limit:
            break
        path = item.get("video_path_v6")
        if item.get("status") == "rejected":      # 폐기한 소재는 영상이 있어도 올리지 않는다
            continue
        if item.get("status_v6") != "video_done" or item.get("youtube_id") or not path or not Path(path).exists():
            continue
        _d = dedupe_guard.dup_of(db, _n)
        if _d is not None:       # 같은 소재가 이미 채널에 있으면 올리지 않음
            print(f"  [중복 업로드 막음] #{_n} ← 이미 올라간 #{_d} (올리려면 allow_dup=True)")
            item["dup_of"] = _d
            continue
        title, description = youtube_meta(item)
        body = {
            "snippet": {"title": title, "description": description, "categoryId": "27", "tags": youtube_tags(item)},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": True},                                  # '변경되거나 합성된 콘텐츠(AI 사용)': 예. 유료 프로모션은 기본값(아니요)
        }
        slot = next_slot(slots, used, now, kst) if slots else None
        if slot:
            body["status"]["publishAt"] = slot      # private + publishAt = 그 시각에 자동 공개
        media = MediaFileUpload(path, mimetype="video/mp4", resumable=True)
        try:
            res = yt.videos().insert(part="snippet,status", body=body, media_body=media).execute()
        except Exception as e:      # 새 필드(합성 콘텐츠 표시)를 못 받으면 그 필드만 빼고 다시 올린다
            print(f"업로드 실패({e}) -> containsSyntheticMedia 없이 재시도")
            body["status"].pop("containsSyntheticMedia", None)
            media = MediaFileUpload(path, mimetype="video/mp4", resumable=True)
            res = yt.videos().insert(part="snippet,status", body=body, media_body=media).execute()
        item["youtube_id"] = res["id"]
        _pl = os.environ.get("YT_PLAYLIST")
        if _pl is None:
            try: _pl = json.loads(Path("playlists.json").read_text(encoding="utf-8")).get("rap" if item.get("rap") else "shorts", "")      # 랩 버전은 랩 재생목록
            except Exception: _pl = ""
        if _pl:
            import playlist as _pls
            _pls.add_to_named(yt, _pl, res["id"])
        if os.environ.get("YT_THUMBNAIL", "on").lower() not in ("off", "0", "false"):   # 썸네일 자동 설정: 기본 켬 (끄려면 YT_THUMBNAIL=off). 토큰에 youtube.force-ssl 권한 필요
            import thumb_guard as _tg
            try:
                _png = _tg.ensure_png(_n, item)
                _ok, _why = _tg.apply(yt, res["id"], _png)
            except Exception as e:
                _ok, _why = False, f"썸네일 준비 실패: {str(e)[:200]}"
            item["thumb_ok"] = bool(_ok)
            if _ok:
                item.pop("thumb_err", None)
                print(f"  썸네일 설정 완료: {Path(path).stem}")
            else:
                item["thumb_err"] = _why
                print(f"  ⚠ 썸네일 설정 실패(영상은 올라감, thumb_sweep 이 다시 시도): {_why}")
        if os.environ.get("YT_CAPTIONS", "off").lower() in ("on", "1", "true"):   # 수동 자막(한국어) 추가(YT_CAPTIONS=on 일 때만, 기본 꺼짐): 영상 옆 .srt 를 올린다 (토큰에 youtube.force-ssl 권한 필요, 쿼터 약 400)
            _srt = Path(path).with_suffix(".srt")
            if not _srt.exists():
                print(f"  자막 파일 없음(건너뜀): {_srt.name}")
            else:
                try:
                    yt.captions().insert(part="snippet",
                                         body={"snippet": {"videoId": res["id"], "language": "ko", "name": "한국어", "isDraft": False}},
                                         media_body=MediaFileUpload(str(_srt), mimetype="application/octet-stream")).execute()
                    print(f"  수동 자막(한국어) 추가: {_srt.name}")
                except Exception as e:
                    print(f"  수동 자막 추가 실패(영상은 올라감): {str(e)[:300]}")
        item["uploaded_at"] = datetime.now(kst).isoformat()
        if slot:
            item["publish_at"] = slot
            used.add(slot)
        DB.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
        when = f" (예약 공개 {datetime.fromisoformat(slot.replace('Z', '+00:00')).astimezone(kst):%m-%d %H:%M} KST)" if slot else ""
        print(f"업로드(비공개{'→예약' if slot else ''}): {item.get('country')} -> {res['id']}{when}")
        done += 1
    print(f"완료: {done}개")


if __name__ == "__main__":
    main()
