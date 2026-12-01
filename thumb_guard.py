# -*- coding: utf-8 -*-
"""썸네일이 빠지는 일을 막는 공용 로직.
- ensure_png: 썸네일 PNG가 없으면 그 자리에서 만든다 (배경이 없으면 영상 한 장면, 그것도 없으면 그라데이션)
- apply: JPEG(2MB 미만) 변환 후 유튜브에 설정, 일시 오류는 재시도, 영구 오류(권한/인증)는 이유를 알려 준다
- 결과는 소재(item)에 thumb_ok / thumb_err 로 기록 → thumb_sweep.py 가 실패·누락분만 다시 시도"""
import io
import os
import subprocess
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent


def _frame_bg(video, idx):
    """영상 1초 지점 프레임을 thumb_bg/번호.jpg 로 저장 (배경 이미지가 하나도 없을 때의 대체)"""
    out = BASE / "thumb_bg" / f"{idx:03d}.jpg"
    try:
        if not Path(video).exists():
            return False
        out.parent.mkdir(exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", str(video), "-frames:v", "1", "-q:v", "3", str(out)], check=True, timeout=60)
        return out.exists()
    except Exception:
        return False


def ensure_png(idx, item, channel=None, handle="@gonmauY", style=None):
    import make_thumbnail as mt
    from thumb_redo import has_background
    vp = item.get("video_path_v6") or item.get("video_path")
    import re
    stem = Path(re.split(r"[\\/]", str(vp))[-1]).stem if vp else f"{idx}"   # 윈도우 경로로 저장된 소재도 파일명만 안전하게
    out = mt.OUT_DIR / f"{stem}.png"
    if out.exists():
        return out
    mt.OUT_DIR.mkdir(exist_ok=True)
    channel = channel or os.environ.get("CHANNEL_NAME") or "gonmauY"
    style = style or os.environ.get("THUMB_STYLE", "hook")
    if not has_background(idx, item) and vp:
        _frame_bg(vp, idx)      # (윈도우 경로면 영상 파일을 못 찾아 건너뜀 → 그라데이션 배경)
    if style == "classic":
        im = mt.make(idx, item, channel, handle, "avatar.png")
    elif style == "pop":
        import thumb_pop
        im = thumb_pop.make(idx, item, channel, handle, "avatar.png", mt.background)
    else:
        import thumb_hook
        im = thumb_hook.make(idx, item, channel, handle, "avatar.png", mt.background)
    im.save(out)
    return out


def _jpeg(png):
    from PIL import Image
    im = Image.open(png).convert("RGB")
    buf = io.BytesIO()
    q = 92
    while True:
        buf.seek(0); buf.truncate(); im.save(buf, "JPEG", quality=q)
        if buf.tell() < 1_900_000 or q <= 50:
            break
        q -= 10
    out = Path(png).with_suffix(".jpg")
    out.write_bytes(buf.getvalue())
    return out


def apply(yt, vid, png, tries=3, wait=45):
    """(성공 여부, 메시지). 같은 영상에 처리 중 자동 썸네일이 덮어쓰는 일에 대비해 시간을 두고 다시 설정한다."""
    from googleapiclient.http import MediaFileUpload
    try:
        jp = _jpeg(png)
    except Exception as e:
        return False, f"이미지 변환 실패: {str(e)[:120]}"
    msg = ""
    for t in range(tries):
        if t:
            time.sleep(wait)
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(jp), mimetype="image/jpeg")).execute()
            msg = ""
        except Exception as e:
            s = str(e)
            if "forbidden" in s.lower() or "403" in s or "insufficient" in s.lower() or "invalid_scope" in s:
                return False, "권한 없음: 토큰에 youtube.force-ssl 권한이 없거나, 채널이 '맞춤 썸네일' 사용 인증(휴대폰 인증)을 안 했습니다 → " + s[:150]
            msg = s[:160]
            if t == tries - 1:
                return False, "썸네일 설정 실패: " + msg
            continue
    return True, ""
