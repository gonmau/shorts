# -*- coding: utf-8 -*-
"""쇼츠 배경음: 롱폼과 같은 합성 음악(lf_bgm)을 소재 분위기 하나로 깔고, 내레이션이 나오면 자동으로 줄인다.
켜기: 환경변수 SHORTS_BGM=on (워크플로 입력 bgm=on / 저장소 변수 SHORTS_BGM=on). 소재별로 item['bgm_mood'] 로 분위기를 직접 정할 수도 있다."""
import os
import subprocess
import tempfile
from pathlib import Path

import lf_bgm

REL_DB = float(os.environ.get("SHORTS_BGM_REL_DB", "9") or 9)   # 배경음을 목소리보다 몇 dB 작게 깔지(작을수록 크게 들림)

RULES = [  # (분위기, 키워드) 위에서부터 먼저 맞는 것
    ("tension_high", ("폭발", "폭탄", "침몰", "사망", "전쟁", "학살", "붕괴", "홍수", "추락", "총", "살해", "전투")),
    ("suspense", ("계획", "비밀", "작전", "실험", "첩보", "암살", "음모", "탄저", "독", "스파이")),
    ("relief", ("구조", "생존", "살렸", "화해", "기적")),
]


def pick_mood(item):
    if item.get("bgm_mood"):
        return str(item["bgm_mood"])
    txt = " ".join(str(item.get(k) or "") for k in ("narration", "title_line1", "title_line2", "topic"))
    for mood, kws in RULES:
        if any(k in txt for k in kws):
            return mood
    return "mystery"


def enabled(item=None):
    v = str(os.environ.get("SHORTS_BGM", "off")).lower()
    if item is not None and item.get("bgm") in ("on", "off"):
        return item["bgm"] == "on"
    return v in ("on", "1", "true")


def apply(video_path, item):
    """영상 파일(video_path)에 배경음을 섞어 같은 경로로 저장. 실패하면 원본 유지."""
    video_path = Path(video_path)
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video_path)], text=True).strip())
    mood = pick_mood(item)
    with tempfile.TemporaryDirectory() as td:
        wav, tmp = Path(td) / "bgm.wav", Path(td) / "out.mp4"
        lf_bgm.make(dur, [(0.0, dur, mood)], wav, fade=1.5)
        lf_bgm.mix_into(video_path, wav, tmp, rel_db=REL_DB)
        video_path.write_bytes(tmp.read_bytes())
    print(f"배경음 적용: {mood} (목소리보다 {REL_DB:g}dB 작게)")
    return mood
