# -*- coding: utf-8 -*-
"""쇼츠 여러 개를 묶어 가로(16:9) 롱폼 영상 1개로 만든다. (쇼츠 영상을 이어 붙이는 게 아니라 같은 재료로 새로 합성)

- 소재 선택: --mode auto (영상이 끝난 소재 중 아직 롱폼에 안 쓴 것을 번호순으로 / --theme 으로 분야 지정)
             --mode manual --indexes "109,110,115-118"
- 개수 제한: 3~30개 (--min/--max), 전체 예상 길이 40분 이하
- 음성/이미지는 소재마다 다시 만든다(Actions에는 예전 파일이 없으므로). facts_db.json 은 바꾸지 않아도 되고 커밋하지 않는다.
- 결과: longform_out/longform_<번호>.mp4 / .png(썸네일) / .txt(제목+설명+챕터), 기록은 longform_db.json (쇼츠 DB와 별도)
"""
import argparse
from scenes import item_scene_count
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

BASE = Path(__file__).resolve().parent
LF_DB = BASE / "longform_db.json"
OUT = BASE / "longform_out"
WORK = BASE / "longform_work"
W, H = 1920, 1080
FPS = 30
BOX = (60, 40)                 # 이미지 박스 왼쪽 위 (1000x1000)
PANEL_X = 1120                 # 오른쪽 패널 시작 x
PANEL_W = W - PANEL_X - 60
BG = (250, 250, 252)
COLOR2 = (200, 0, 255)
MIN_N, MAX_N, MAX_MIN = 3, 30, 40   # 개수 3~30, 예상 길이 40분 이하
def _detect_en(base):
    """영어 채널 여부. 두 채널 파일이 섞인 폴더도 local_ui.py와 같은 규칙으로 판별 (channel.txt > 파일 구성 > generate_tts.py 내용)"""
    has_en, has_ko = (base / "generate_topics.py").exists(), (base / "generate_culture_facts.py").exists()
    if has_en and has_ko:
        try:
            return (base / "channel.txt").read_text(encoding="utf-8").strip().lower() == "en"
        except Exception:
            try:
                return "ko-KR-SunHiNeural" not in (base / "generate_tts.py").read_text(encoding="utf-8")
            except Exception:
                return False
    return has_en and not has_ko

IS_EN = _detect_en(BASE)
import ko_text as KT  # noqa: E402
DISP = (lambda x: str(x or "").strip()) if IS_EN else KT.disp_country   # 한국어 채널: 나라 이름을 한국어 표기로 통일 (음성이 영어/한국어로 섞이지 않게)


# ---------------------------------------------------------------- 선택
def load_json(path, default):
    if Path(path).exists():
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def parse_indexes(text):
    out = []
    for part in re.split(r"[,\s]+", str(text or "").strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)-(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out.extend(range(min(a, b), max(a, b) + 1))
        elif part.isdigit():
            out.append(int(part))
        else:
            raise SystemExit(f"번호 형식 오류: '{part}' (예: 109,110,115-118)")
    seen, uniq = set(), []
    for i in out:
        if i not in seen:
            seen.add(i)
            uniq.append(i)
    return uniq


EST_SCALE = 1.0   # 롱폼 확장 대본은 쇼츠보다 길어서(약 2배) 길이 예상에 곱한다


def est_seconds(item):
    return _est_seconds(item) * EST_SCALE


def _est_seconds(item):
    # 음성이 이미 만들어져 있으면 실제 길이(타이밍 파일의 마지막 문장 끝)를 사용
    try:
        tp = item.get("timing_path_v2")
        if tp and os.path.exists(tp):
            sents = json.load(open(tp, encoding="utf-8")).get("sentences") or []
            if sents:
                return float(sents[-1]["end"]) + 0.5
    except Exception:
        pass
    n = len(re.sub(r"\s+", "", str(item.get("narration", ""))))
    return n / (6.0 if not IS_EN else 13.0)   # 한국어 약 6자/초, 영어 약 13자/초(공백 제외)


def used_indexes(lf_db):
    return {i for rec in lf_db for i in rec.get("members", [])}


def _check_add(db, idxs):
    for i in idxs:
        if not (0 <= i < len(db)) or not str(db[i].get("narration", "")).strip():
            raise SystemExit(f"{i}번 소재가 없거나 대본이 없습니다.")
        if db[i].get("status") == "rejected":
            raise SystemExit(f"{i}번은 폐기(rejected)된 소재입니다.")


def select_members(db, lf_db, mode, indexes, theme, count, start, lo, hi, exclude=(), add=()):
    """exclude: 자동/수동 선택 결과에서 빼고 싶은 번호, add: 꼭 넣고 싶은 번호(자동 선택 개수에 포함, 목록 끝에 추가)"""
    exclude, add = {int(x) for x in exclude}, [int(x) for x in add]
    _check_add(db, add)
    if mode == "manual":
        idxs = [i for i in parse_indexes(indexes) if i not in exclude] + [i for i in add if i not in parse_indexes(indexes)]
        if not idxs:
            raise SystemExit("manual 모드는 번호(indexes)가 필요합니다. 예: 109,110,115-118")
        for i in idxs:
            if not (0 <= i < len(db)) or not str(db[i].get("narration", "")).strip():
                raise SystemExit(f"{i}번 소재가 없거나 대본이 없습니다.")
            if db[i].get("status") == "rejected":
                raise SystemExit(f"{i}번은 폐기(rejected)된 소재입니다.")
        if not (lo <= len(idxs) <= hi):
            raise SystemExit(f"한 번에 {lo}~{hi}개만 묶을 수 있습니다. (입력 {len(idxs)}개)")
        total = sum(est_seconds(db[i]) for i in idxs)
        if total > MAX_MIN * 60:
            raise SystemExit(f"예상 길이 {total / 60:.0f}분이 너무 깁니다 (최대 {MAX_MIN}분). 개수를 줄여 주세요.")
        return idxs

    count = max(lo, min(hi, int(count)))
    used = used_indexes(lf_db)
    pool = [i for i, f in enumerate(db)
            if i >= start and f.get("status") == "video_done" and str(f.get("narration", "")).strip() and i not in used
            and i not in exclude and i not in add]
    if theme and theme.strip():
        import longform_pick as LP          # 나라/분야/자유 키워드를 구분해서 거르고, 나라 없이 분야만이면 나라가 골고루 섞이게 정렬
        pool = LP.select(pool, db, theme)
    chosen, total = [], 0.0
    for i in pool:
        s = est_seconds(db[i])
        if total + s > MAX_MIN * 60:
            break
        chosen.append(i)
        total += s
        if len(chosen) >= max(0, count - len(add)):
            break
    chosen = chosen + add                       # 꼭 넣을 소재는 목록 끝에 (순서는 자동 배치나 ②에서 조정)
    if len(chosen) < lo:
        raise SystemExit(f"조건에 맞는 소재가 {len(chosen)}개뿐입니다 (최소 {lo}개 필요). "
                         f"영상이 끝나고 롱폼에 안 쓴 소재가 더 필요하거나 theme/start_index를 바꿔 주세요.")
    return chosen


def _fun_scores(db, idxs):
    """소재별 '재미' 점수. 유튜브 성과(yt_stats.json: 조회수·평균 시청률)가 있으면 그걸 쓰고, 없으면 훅 문장으로 추정한다."""
    import math
    stats = {}
    try:
        snaps = load_json(BASE / "yt_stats.json", [])
        for v in (snaps[-1]["videos"] if snaps else []):
            stats[v.get("id")] = (float(v.get("views", 0) or 0), float(v.get("averageViewPercentage", 0) or 0))
    except Exception:
        pass
    out = {}
    for i in idxs:
        f = db[i]
        st_ = stats.get(f.get("youtube_id"))
        if st_ and st_[0] >= 20:                                  # 조회가 어느 정도 있는 영상만 실제 성과로 판단
            out[i] = 3.0 + math.log1p(st_[0]) * 0.5 + st_[1] / 50.0
            continue
        hook = str(f.get("hook") or f.get("title_line1") or "")
        sc = 0.0
        sc += 1.0 if re.search(r"\d", hook) else 0.0                          # 숫자
        sc += 0.8 if re.search(r"[?]|까요|다고|대요", hook) else 0.0              # 질문/의외 어투
        sc += 0.8 if re.search(r"벌금|금지|불법|허용|못|없|돈|값|세금|무료|바로|즉시|Fine|ban|illegal|free|price", hook, re.I) else 0.0
        sc += 0.4 if 12 <= len(hook) <= 40 else 0.0
        out[i] = sc
    return out


def order_members(db, idxs):
    """롱폼 챕터 순서를 흐름에 맞게 정한다: 맨 앞에 가장 재밌는 소재, 중간(약 60% 지점)에 다음으로 강한 소재로 흐름 유지,
    마지막은 그다음 강한 소재로 마무리. 나머지는 이웃한 챕터의 분야/나라가 겹치지 않게 번갈아 채운다. (수동 순서를 정하려면 manual 번호 순서를 그대로 쓰세요)"""
    idxs = list(idxs)
    n = len(idxs)
    if n < 4:
        return idxs
    sc = _fun_scores(db, idxs)
    ranked = sorted(idxs, key=lambda i: (-sc[i], i))
    slot = {0: ranked[0], max(1, round((n - 1) * 0.6)): ranked[1], n - 1: ranked[2]}
    rest = ranked[3:]
    order = [None] * n
    for pos, i in slot.items():
        order[pos] = i

    def tag(i):
        f = db[i]
        return str(f.get("theme") or ""), str(f.get("country") or "")
    for pos in range(n):
        if order[pos] is not None:
            continue
        prev = order[pos - 1] if pos > 0 else None
        nxt = order[pos + 1] if pos + 1 < n else None
        pick = None
        for i in rest:
            ok = True
            for nb in (prev, nxt):
                if nb is not None and (tag(i)[0] and tag(i)[0] == tag(nb)[0] or tag(i)[1] == tag(nb)[1]):
                    ok = False
            if ok:
                pick = i
                break
        pick = pick if pick is not None else rest[0]
        rest.remove(pick)
        order[pos] = pick
    return order



def subtitles_mode():
    import subtitles
    return subtitles.caption_mode()


# ---------------------------------------------------------------- 재료 준비
def _mine(db, idx):
    try:
        import cuts
        cuts.apply_my_images(db, idx)
    except Exception as e:
        print(f"    내 사진 적용 건너뜀 ({type(e).__name__}: {e})", flush=True)


def _topic(i, item):
    """목록에 보일 주제: 한국어 채널이면 topic_ko.json 의 한국어 번역 사용"""
    if IS_EN:
        return item.get("topic", "")
    try:
        import topic_ko
        return topic_ko.shown(i, item)
    except Exception:
        return item.get("topic", "")


def run_py(*args):
    print("  $ python", " ".join(args), flush=True)
    r = subprocess.run([sys.executable, *args], cwd=BASE)
    return r.returncode == 0


def prepare_assets(idx):
    """음성 + 이미지를 (다시) 만든다. 이미 있으면 각 스크립트가 알아서 건너뜀/재사용."""
    # 대본을 고쳐서 이미지 검색어가 지워진 소재는 새 대본 기준으로 검색어를 다시 만든다 (이미 있으면 그대로)
    run_py("generate_script.py", "--extras-only", "--index", str(idx))
    ok = run_py("generate_tts.py", "--index", str(idx))
    run_py("fetch_images.py", "--index", str(idx))   # 키가 없으면 대체 카드로 진행
    return ok


# ---------------------------------------------------------------- 화면 조각
def _font(size, bold=True):
    import build_video as B
    fp = B.find_font(size, bold=bold)
    return ImageFont.truetype(fp, size) if fp else ImageFont.load_default()


def _wrap_fit(draw, text, width, start, min_size=44, max_lines=3):
    for size in range(start, min_size - 1, -2):
        f = _font(size)
        lines, cur = [], ""
        for w in str(text).split():
            t = w if not cur else cur + " " + w
            if cur and draw.textlength(t, font=f) > width:
                lines.append(cur)
                cur = w
            else:
                cur = t
        if cur:
            lines.append(cur)
        if len(lines) <= max_lines and all(draw.textlength(l, font=f) <= width for l in lines):
            return f, lines
    f = _font(min_size)
    return f, [str(text)]


def _avatar(path, size):
    if path and os.path.exists(path):
        im = ImageOps.fit(Image.open(path).convert("RGB"), (size, size))
    else:
        im = Image.new("RGB", (size, size), (60, 90, 200))
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    out = im.convert("RGBA")
    out.putalpha(mask.resize((size, size), Image.Resampling.LANCZOS))
    return out


def segment_background(no, total, title1, title2, country, credit, channel, handle, avatar):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    x0 = PANEL_X
    img.paste(_avatar(avatar, 96), (x0, 48), _avatar(avatar, 96))
    d.text((x0 + 116, 52), channel, font=_font(40), fill=(20, 20, 20))
    d.text((x0 + 116, 100), handle, font=_font(30, bold=False), fill=(110, 110, 120))
    # 번호 배지
    d.ellipse((x0, 220, x0 + 120, 340), fill=COLOR2)
    nf = _font(72)
    tw = d.textlength(str(no), font=nf)
    d.text((x0 + 60 - tw / 2, 236), str(no), font=nf, fill="white")
    d.text((x0 + 140, 262), f"/ {total}", font=_font(44, bold=False), fill=(120, 120, 130))
    # 제목 (1줄 검정, 2줄 강조색)
    y = 400
    for text, color in ((title1, (0, 0, 0)), (title2, COLOR2)):
        if not str(text or "").strip():
            continue
        f, lines = _wrap_fit(d, text, PANEL_W, 76, 46, 3)
        asc, desc = f.getmetrics()
        for l in lines:
            d.text((x0, y), l, font=f, fill=color)
            y += asc + desc + 8
        y += 16
    d.text((x0, H - 150), country, font=_font(40), fill=(60, 60, 70))
    if credit:
        d.text((x0, H - 90), credit[:60], font=_font(28, bold=False), fill=(130, 130, 140))
    return img


SEG_CUES = {}   # 구간 번호 -> 자막 조각 (롱폼 SRT 만들 때 사용)


def build_segment(idx, item, no, total, out_path, channel, handle, avatar):
    import build_video as B
    import subtitles
    from moviepy.editor import AudioFileClip, CompositeVideoClip, ImageClip
    from layout import make_corner_overlay

    country = B.safe_country(item)
    audio_path = B.get_audio_path(item, idx)
    if not audio_path:
        raise FileNotFoundError(f"오디오 없음: {idx}")
    srcs, real = B.load_scene_sources(B.get_visual_paths(idx, item), country, str(item.get("topic") or ""))
    audio = AudioFileClip(str(audio_path))
    dur = float(audio.duration)
    script = item.get("narration") or ""
    timings = B.load_timings(B.get_timing_path(item, idx), dur, script)
    starts = B.scene_starts(script, timings, dur, item_scene_count(item), n_img=B.lead_images(B.get_visual_paths(idx, item)), sent_map=item.get("scene_map"), img_map=item.get("scene_img"))
    srcs = B.apply_scene_order(srcs, item, script)
    n_scenes = len(starts)
    srcs = srcs[:n_scenes]
    print(f"  [{no}/{total}] {idx} {country}: {dur:.1f}초, 이미지 {real}/{item_scene_count(item)}장", flush=True)

    t1, t2 = B.split_title(item)
    credit = (B.credit_label(item) if real else "") or ""
    bg = ImageClip(np.array(segment_background(no, total, t1, t2, country, credit, channel, handle, avatar))).set_duration(dur)
    scene = B.make_image_box_clip(srcs, dur, starts=starts).set_position(BOX)
    corner = ImageClip(np.array(make_corner_overlay())).set_duration(dur).set_position(BOX)

    caps = []
    stats = [subtitles.region_stats(im) for im in srcs]
    cap_y = BOX[1] + 1000 - subtitles.CAP_H - 18
    cues = subtitles.make_cues(timings, dur)
    SEG_CUES[no] = cues
    for st, en, text in (cues if subtitles.caption_mode() != "srt" else []):   # 롱폼은 핵심 문구 방식이 없어 highlight도 대본 자막으로
        idxs = [k for k in range(n_scenes) if starts[k] < en and (k == n_scenes - 1 or starts[k + 1] > st)] or [0]
        luma = max(stats[k][0] for k in idxs)
        std = max(stats[k][1] for k in idxs)
        caps.append(ImageClip(subtitles.render_caption(text, luma, std)).set_start(st).set_duration(en - st)
                    .set_position((BOX[0], cap_y)))
    final = CompositeVideoClip([bg, scene, corner] + caps, size=(W, H)).set_duration(dur).set_audio(audio)
    write_clip(final, out_path)
    for c in (final, audio):
        try:
            c.close()
        except Exception:
            pass
    return dur


def write_clip(clip, path):
    clip.write_videofile(
        str(path), fps=FPS, codec="libx264", audio_codec="aac", audio_fps=44100, preset="medium", threads=4,
        ffmpeg_params=["-pix_fmt", "yuv420p", "-ac", "2"], logger=None,
    )


def build_intro(title_lines, subtitle, out_path, channel, handle, avatar, seconds=3.0):
    from moviepy.editor import AudioClip, ImageClip
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    av = _avatar(avatar, 120)
    img.paste(av, (W // 2 - 60, 150), av)
    cf = _font(44)
    tw = d.textlength(channel, font=cf)
    d.text((W // 2 - tw / 2, 290), channel, font=cf, fill=(20, 20, 20))
    y = 400
    for k, text in enumerate(title_lines):
        f, lines = _wrap_fit(d, text, W - 240, 96, 56, 2)
        asc, desc = f.getmetrics()
        for l in lines:
            tw = d.textlength(l, font=f)
            d.text((W // 2 - tw / 2, y), l, font=f, fill=(0, 0, 0) if k == 0 else COLOR2)
            y += asc + desc + 10
        y += 20
    if subtitle:
        sf = _font(44, bold=False)
        tw = d.textlength(subtitle, font=sf)
        d.text((W // 2 - tw / 2, y + 30), subtitle, font=sf, fill=(110, 110, 120))
    clip = ImageClip(np.array(img)).set_duration(seconds)
    silent = AudioClip(lambda t: np.zeros((np.size(t), 2)) if np.ndim(t) else np.zeros(2), duration=seconds, fps=44100)
    write_clip(clip.set_audio(silent), out_path)
    return seconds


def concat(parts, out_path):
    exe = shutil.which("ffmpeg")
    if not exe:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
    lst = WORK / "list.txt"
    lst.write_text("".join(f"file '{Path(p).resolve().as_posix()}'\n" for p in parts), encoding="utf-8")
    cmd = [exe, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", str(out_path)]
    r = subprocess.run(cmd)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg concat 실패")
    try:
        import loudness; loudness.normalize(out_path)      # 롱폼도 -14 LUFS 로 (LOUDNORM=off 로 끔)
    except Exception as _e:
        print(f"  (음량 맞춤 건너뜀: {_e})")


# ---------------------------------------------------------------- 제목/설명/썸네일
def fmt_time(sec):
    sec = int(round(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}" if sec < 3600 else f"{sec // 3600}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


def make_title(db, members, theme, custom):
    if custom:
        return custom.strip()[:95]
    n = len(members)
    first = DISP(db[members[0]].get("country", ""))
    import longform_pick as LP
    tl = [t for t in LP.label(theme).split(", ") if t]
    if IS_EN:
        base = f"{n} {' & '.join(x.strip().title() for x in tl) + ' ' if tl else ''}Korean Culture Facts That Surprise Foreigners"
    elif tl:
        g = LP.parse(theme, db)
        if g["countries"] and not g["fields"] and not g["free"]:
            base = f"{' · '.join(g['countries'])} 문화 상식 {n}가지"          # 나라만 고른 롱폼: 그 나라 이야기
        else:
            base = f"세계의 {' · '.join(tl)} {n}가지 | {first} 외"
    else:
        base = f"세계 문화 상식 {n}가지 | {first}부터 {DISP(db[members[-1]].get('country', ''))}까지"
    return base[:95]


def make_description(db, members, durations, intro_len, title, extra=None, names=None):
    import common
    lines = []
    t = intro_len
    chapters = [("00:00", "Intro" if IS_EN else "오프닝")]
    for no, (idx, dur) in enumerate(zip(members, durations), start=1):
        it = db[idx]
        t1, t2 = (it.get("title_line1") or "", it.get("title_line2") or "")
        if names and names.get(idx):                   # 직접 정한 챕터 이름(대본의 head)이 있으면 그대로
            name = f"{no}. {names[idx]}"
        elif it.get("status") == "deep_part":          # 심층편: 챕터 이름은 소주제만 (나라 이름 반복 X)
            name = f"{no}. {t1 or it.get('topic', '')}"
        else:
            name = f"{no}. {DISP(it.get('country', ''))} - {(t1 + ' ' + t2).strip() or it.get('topic', '')}"
        chapters.append((fmt_time(t), name[:90]))
        t += dur
    for et, en_ in (extra or []):
        chapters.append((fmt_time(et), en_))
    lines.append("\n".join(f"{a} {b}" for a, b in chapters))
    credits, seen = [], set()
    for idx in members:
        for l in common.image_credit_lines(db[idx]):
            if l not in seen:
                seen.add(l)
                credits.append(l)
    tags = []
    for idx in members:
        for tg in common.youtube_tags(db[idx])[:2]:
            if tg not in tags:
                tags.append(tg)
    _lead = []
    try:                                              # 심층편: 설명란 맨 위에 오프닝 요약 문단
        if db[members[0]].get("status") == "deep_part":
            import deep as _D
            _lead = [str((_D.load().get(str(db[members[0]].get("deep_of"))) or {}).get("intro_text") or "").strip()]
    except Exception:
        _lead = []
    tail = [common.CHANNEL_BLURB, " ".join("#" + x for x in (tags[:10] + list(common.FIXED_TAGS)[:3]))]
    head = "\n".join(f"{a} {b}" for a, b in chapters)
    make_description.full_credits = ""
    LIMIT = 4900      # 유튜브 설명란은 5000 바이트 제한 (한글은 글자당 3바이트)

    def _b(txt):
        return len(txt.encode("utf-8"))
    head = "\n\n".join([x for x in _lead if x] + [head])
    full = "\n\n".join([head] + (["\n".join(credits)] if credits else []) + tail)
    if _b(full) <= LIMIT:
        return full
    # 너무 길면: 설명란에는 작가(라이선스)만 소재별로 짧게, 링크가 있는 전체 출처는 따로 저장 (고정 댓글에 붙여넣기)
    make_description.full_credits = "\n".join(credits)
    compact = []
    for no, idx in enumerate(members, start=1):
        it = db[idx]
        cr = (it.get("image_credits") or []) + (it.get("edit_credits") or [])
        names, got = [], set()
        for c in sorted(cr, key=lambda c: c.get("scene", 0)):
            lic = str(c.get("license") or "").strip()
            usr = str(c.get("user") or "").strip()
            if c.get("source") in ("commons", "openverse") or (c.get("source") == "user" and lic and not lic.lower().startswith("cc0") and (usr or c.get("page"))):
                key = (usr, lic)
                if key not in got:
                    got.add(key)
                    names.append(f"{usr or 'unknown'} ({lic})" if lic else (usr or "unknown"))
        pix = any(c.get("source", "pixabay") == "pixabay" for c in cr)
        if pix:
            names.append("Pixabay")
        if names:
            compact.append(f"[{no}] {DISP(it.get('country', ''))}: " + ", ".join(names))
    note = ("Photo credits (cropped/zoomed). Full source links are in the pinned comment:" if IS_EN
            else "사진 출처 (자르기/확대 사용). 원본 링크 전체는 고정 댓글에 있습니다:")
    body = [head, note]
    fixed = _b("\n\n".join([head, note] + tail)) + 4
    room = LIMIT - fixed
    used = []
    for ln in compact:
        if _b("\n".join(used + [ln])) > room:
            used.append("…")
            break
        used.append(ln)
    return "\n\n".join([head, note + "\n" + "\n".join(used)] + tail)


def _lead_thumb(custom_):
    """완성 썸네일(plan.thumb.image)이 있으면 인트로 첫 화면에 쓸 이미지로"""
    try:
        t = (custom_ or {}).get("thumb") or {}
        if t.get("image") and Path(t["image"]).exists():
            from PIL import Image as _I
            return _I.open(t["image"])
    except Exception:
        pass
    return None


def make_thumbnail(db, members, title, out_path, thumb=None):
    thumb = thumb or {}
    if thumb.get("mode") == "module":      # 소재 사진을 그대로 쓰는 전용 썸네일 (예: thumb_territory.make_hero)
        try:
            import importlib
            import build_video as B
            mod = importlib.import_module(thumb["module"])
            paths = []
            for i in members:
                ps = B.get_visual_paths(i, db[i])
                paths.append(ps[0] if ps else None)
            mod.make_hero(paths, out_path, thumb.get("lang", "ko"))
            return
        except Exception as e:
            print(f"전용 썸네일 실패({type(e).__name__}: {e}) → 기본 썸네일로", flush=True)
    if thumb.get("mode") == "final" and thumb.get("image") and Path(thumb["image"]).exists():   # 이미 완성된 썸네일 그대로 사용
        from PIL import Image as _I
        _I.open(thumb["image"]).convert("RGB").resize((1280, 720)).save(out_path)
        return
    if thumb:   # 직접 꾸민 썸네일 (UI 에서 저장한 longform_plan.json 의 thumb)
        try:
            import lf_thumb
            parts = {k: thumb.get(k) for k in ("banner", "big", "count") if thumb.get(k) is not None}
            if thumb.get("mode") == "image" and thumb.get("image") and Path(thumb["image"]).exists():
                lf_thumb.make_custom(thumb["image"], title, out_path, en=IS_EN, parts=parts)
                return
            sel = [m for m in (thumb.get("members") or []) if m in members] or members
            lf_thumb.make(db, sel, title, out_path, en=IS_EN, parts=parts)
            return
        except Exception as e:
            print(f"  직접 꾸민 썸네일 실패 -> 자동 썸네일 ({type(e).__name__}: {e})", flush=True)
    try:   # 사진 콜라주 + 국기 + 지구본 + 큰 제목 (실패하면 아래 예전 방식으로)
        import lf_thumb
        lf_thumb.make(db, members, title, out_path, en=IS_EN)
        return
    except Exception as e:
        print(f"  새 썸네일 실패 -> 예전 방식으로 만듭니다 ({type(e).__name__}: {e})", flush=True)
    import build_video as B
    it = db[members[0]]
    paths = B.get_visual_paths(members[0], it)
    base = None
    for p in paths:
        if Path(p).exists():
            base = Image.open(p).convert("RGB")
            break
    if base is None:
        base = Image.new("RGB", (1280, 720), (60, 90, 200))
    base = ImageOps.fit(base, (1280, 720), Image.Resampling.LANCZOS, centering=(0.5, 0.4))
    shade = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for y in range(720):
        sd.line((0, y, 1280, y), fill=(0, 0, 0, int(170 * (y / 720) ** 1.5)))
    base = Image.alpha_composite(base.convert("RGBA"), shade)
    d = ImageDraw.Draw(base)
    f, lines = _wrap_fit(d, title.split("|")[0].strip(), 1160, 104, 56, 3)
    asc, desc = f.getmetrics()
    y = 720 - 40 - (asc + desc + 8) * len(lines)
    for l in lines:
        tw = d.textlength(l, font=f)
        d.text(((1280 - tw) / 2, y), l, font=f, fill=(255, 226, 0), stroke_width=8, stroke_fill=(0, 0, 0))
        y += asc + desc + 8
    base.convert("RGB").save(out_path)


# ---------------------------------------------------------------- 새 화면(rich) 파이프라인
def _next_info(db, members, k):
    if k + 1 >= len(members):
        return None
    it = db[members[k + 1]]
    return str(it.get("topic") or it.get("title_line1") or it.get("country") or "") if IS_EN else str(it.get("country") or "")


def _preview_out(args, db, members, recs, LS, R):
    """--preview: 영상 없이 단계별 결과만 longform_out/ 에 저장 (디스코드로 보냄)"""
    from PIL import Image, ImageDraw
    import build_video as B
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("preview_*"):
        old.unlink()
    scripts_json = BASE / "longform_scripts.json"
    if args.preview in ("script", "voice"):
        blocks = []
        for n, i in enumerate(members, 1):
            blocks.append(LS.scenario_text(db[i], recs[i], n))
        (OUT / "preview_script.txt").write_text("\n\n".join(f"[{i}] {DISP(db[i].get('country', ''))} - {_topic(i, db[i])}\n" + " ".join(str(recs[i].get('narration', '')).split())
                                                                for i in members), encoding="utf-8")
        (OUT / "preview_scenario.txt").write_text("\n\n".join(blocks), encoding="utf-8")
    if args.preview == "cuts":
        import cuts as CU
        txt, rows = CU.cutsheet(db, members, recs)
        (OUT / "preview_cutsheet.txt").write_text(txt, encoding="utf-8")
        import csv
        with open(OUT / "preview_cutsheet.csv", "w", encoding="utf-8-sig", newline="") as f_:
            csv.writer(f_).writerows(rows)
        CU.make_candidates(db, members)
        for f_ in CU.OUT.glob("cands_*.jpg"):
            shutil.copy(f_, OUT / ("preview_" + f_.name))
        print("컷 시트와 후보 사진 시트를 만들었습니다.", flush=True)
    if args.preview == "images":
        W, H, cols = 270, 480, 6
        sheets = []
        for i in members:
            ps = B.get_visual_paths(i, db[i])
            tiles, miss = [], 0
            for p in ps[:12]:
                try:
                    im = Image.open(p).convert("RGB")
                    im.thumbnail((W, H))
                    tiles.append(im)
                except Exception:
                    miss += 1
            rows = max(1, (len(tiles) + cols - 1) // cols)
            sh = Image.new("RGB", (cols * W, rows * H + 40), (20, 20, 24))
            d = ImageDraw.Draw(sh)
            try:
                from PIL import ImageFont
                f = R.font(28) if hasattr(R, "font") else ImageFont.load_default()
            except Exception:
                f = None
            d.text((10, 6), f"{i} {DISP(db[i].get('country', ''))} - 사진 {len(tiles)}장" + (f" (빠짐 {miss})" if miss else ""), fill=(255, 255, 255), font=f)
            for k, im in enumerate(tiles):
                sh.paste(im, ((k % cols) * W, 40 + (k // cols) * H))
            fp = OUT / f"preview_images_{i}.jpg"
            sh.convert("RGB").save(fp, quality=82)
            sheets.append(fp)
        print(f"사진 미리보기 {len(sheets)}장 저장", flush=True)
    if args.preview == "voice":
        for i in members:
            a = recs[i].get("audio")
            if a and Path(a).exists():
                import subprocess as sp
                out = OUT / f"preview_voice_{i}.mp3"
                sp.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(a), "-b:a", "96k", str(out)])
        print("음성 미리보기 저장", flush=True)
    print("미리 보기 완료 (영상은 만들지 않았습니다).", flush=True)


def run_rich(args, db, lf_db, members):
    import longform_render as R
    import longform_script as LS
    import build_video as B
    import subtitles as _sub
    OUT.mkdir(exist_ok=True)
    WORK.mkdir(exist_ok=True)
    t0 = time.time()
    R.BRAND.update(R.load_brand())
    if R.BRAND.get("channel"):
        args.channel = R.BRAND["channel"]
    if R.BRAND.get("handle"):
        args.handle = R.BRAND["handle"]
    print(f"채널 표시: {args.channel} {args.handle} / 이미지 {R.avatar_file(args.avatar) or '없음(이름 첫 글자 원으로 대신)'} / 오른쪽 위 표시 {'켬' if R.BRAND.get('hud', True) else '끔'}", flush=True)
    client = models = None
    if args.no_expand:
        print("확장 대본 사용 안 함 (--no-expand): 쇼츠 대본과 음성을 그대로 사용합니다", flush=True)
    elif LS.enabled():
        try:
            client, models = LS.client_models()
        except Exception as e:
            print(f"AI 연결 실패 -> 쇼츠 대본으로 대신합니다 ({type(e).__name__}: {e})", flush=True)
    else:
        print("GROQ_API_KEY가 없거나 LF_EXPAND=0 -> 쇼츠 대본으로 대신합니다", flush=True)

    only = set(parse_indexes(args.only)) if args.only else set()
    clips_on = bool(args.clips or os.environ.get("LF_CLIPS", "0") == "1")
    # 1) 이미지 + 확장 대본 + 음성
    recs, countries_all = {}, [DISP(db[i].get("country", "")) for i in members if LS._known_country(db[i])]
    for k, idx in enumerate(members):
        print(f"\n== {'대본 준비' if args.plan_only else '재료 준비'} {idx} {db[idx].get('country', '')} ({k + 1}/{len(members)})", flush=True)
        if not args.plan_only and args.preview not in ("script", "cuts"):
            run_py("generate_script.py", "--extras-only", "--index", str(idx))
            _mine(db, idx)                      # 내가 올린/고른 사진(my_images)을 먼저 적용
            run_py("fetch_images.py", "--index", str(idx))
            db = load_json(BASE / "facts_db.json", db)
            _mine(db, idx)
        item = db[idx]
        rec = None
        if client or (not args.no_expand and LS.get_rec(idx).get("narration")):
            me = DISP(item.get("country", ""))
            cands = (LS.EN_PARTNERS if IS_EN else [c for c in dict.fromkeys(countries_all) if c and c != me] + ([] if me == "한국" else ["한국"]))
            target = (not only) or (idx in only)
            try:
                rec = LS.prepare_item(client, models, idx, item, _next_info(db, members, k), cands,
                                      force=bool(args.regen and target), instruction=(args.instruction if target else ""), plan_only=(args.plan_only or args.preview in ('script', 'images', 'cuts')),
                                      resync=bool(args.resync and target), relink=bool(getattr(args, 'relink', False)))
            except Exception as e:
                print(f"  확장 대본 실패 ({type(e).__name__}: {e})", flush=True)
        if args.plan_only or args.preview in ("script", "images", "cuts"):
            if rec:
                recs[idx] = rec
            else:
                print(f"  !! {idx}: 대본을 만들지 못했습니다 (GROQ_API_KEY 확인)", flush=True)
            continue
        if rec is None:
            if client:
                print("  확장 대본을 만들지 못해 이 소재는 쇼츠 대본으로 대신합니다", flush=True)
            if not run_py("generate_tts.py", "--index", str(idx)):
                pass
            db = load_json(BASE / "facts_db.json", db)
            item = db[idx]
            ap_ = item.get("audio_path_v2")
            if ap_ and Path(ap_).exists():
                rec = {"narration": item.get("narration", ""), "audio": ap_, "timing": item.get("timing_path_v2"),
                       "keywords": [], "compare": None,
                       "recap": (str(item.get("title_line1", "")) + " " + str(item.get("title_line2", ""))).strip()}
        if rec:
            if clips_on:
                try:
                    import longform_clips as LC
                    if LC.available():
                        qs_ = rec.get("clip_queries") or rec.get("broll") or []
                        got_ = LC.fetch_for(idx, item, qs_, old=rec.get("clips"))
                        rec = {**rec, "clips": got_}
                        if rec.get("narration") and LS.get_rec(idx).get("narration"):
                            LS.update_rec(idx, {"clips": got_}, lock=False)
                    else:
                        print("  스톡 영상: PEXELS_API_KEY/PIXABAY_API_KEY가 없어 사진만 사용합니다", flush=True)
                except Exception as e:
                    print(f"  스톡 영상 건너뜀 ({type(e).__name__}: {e})", flush=True)
            else:   # 영상 옵션을 껐으면 저장된 영상 배치는 쓰지 않는다
                rec = {**rec, "clips": [], "images": [c for c in (rec.get("images") or []) if isinstance(c, dict) and not c.get("clip")]}
            recs[idx] = rec
        else:
            print(f"  !! {idx}: 음성이 없어 롱폼에서 제외합니다", flush=True)
    members = [i for i in members if i in recs]
    if args.preview:
        return _preview_out(args, db, members, recs, LS, R)
    if args.plan_only:
        countries_ = [DISP(db[i].get("country", "")) for i in members]
        partners_ = [str(((recs[i].get("compare") or {}).get("right") or "")) if LS.compare_on() else "" for i in members]
        old_plan = load_json(BASE / "longform_plan.json", {})
        plan = {"members": members, "mode": args.mode, "theme": args.theme, "title": args.title, "clips": clips_on,
                "created": time.strftime("%Y-%m-%d %H:%M"),
                "intro_auto": LS.intro_text(countries_, len(members), partners_),
                "outro_auto": LS.outro_text([recs[i].get("recap") or str(db[i].get("topic", "")) for i in members])}
        if old_plan.get("members") == members:      # 사람이 고친 오프닝/엔딩 멘트는 유지
            for k_ in ("intro_text", "outro_text"):
                if old_plan.get(k_):
                    plan[k_] = old_plan[k_]
        (BASE / "longform_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
        (BASE / "longform_plan.txt").write_text("\n\n".join(LS.scenario_text(db[i], recs[i], n) for n, i in enumerate(members, 1)), encoding="utf-8")
        print(f"\n대본/시나리오 준비 완료: {len(members)}개 (longform_plan.txt). UI에서 확인/수정한 뒤 '롱폼 만들기'를 누르세요.", flush=True)
        return
    if len(members) < args.min:
        raise SystemExit(f"준비된 소재가 {len(members)}개뿐이라 롱폼을 만들 수 없습니다 (최소 {args.min}개).")
    total = len(members)
    countries = [DISP(db[i].get("country", "")) for i in members]

    for i_ in members:
        _mine(db, i_)
    # 사진 점검: 빠진 사진이 있으면 (색 카드로 대신 들어가기 전에) 알리고, --require-images 면 멈춘다
    lack = []
    for i in members:
        ps_ = B.get_visual_paths(i, db[i])
        miss_ = [n_ + 1 for n_, p_ in enumerate(ps_) if not Path(p_).exists()]
        if miss_ or not ps_:
            lack.append((i, str(db[i].get("country", "")), miss_ or ["전부"], len(ps_)))
    if lack and (args.fill_images or os.environ.get("LF_FILL_IMAGES", "0") == "1"):
        # 빠진 사진을 먼저 받아 채운다 (GitHub Actions 는 PC의 사진이 없어서 꼭 필요). Pixabay/Commons, PIXABAY_API_KEY 필요
        print(f"\n빠진 사진을 받는 중: {len(lack)}개 소재", flush=True)
        for i, c_, m_, n_ in lack:
            r_ = subprocess.run([sys.executable, str(BASE / "fetch_images.py"), "--index", str(i)], capture_output=True, text=True, encoding="utf-8", errors="replace")
            last_ = ((r_.stdout + r_.stderr).strip().splitlines() or [""])[-1]
            print(f"   {i} {c_}: {'받음' if r_.returncode == 0 else '실패'} {last_[:100]}", flush=True)
        db = load_json(BASE / "facts_db.json", db)   # fetch_images 가 갱신한 이미지 경로 반영
        for i_ in members:
            _mine(db, i_)
        lack = []
        for i in members:
            ps_ = B.get_visual_paths(i, db[i])
            miss_ = [n_ + 1 for n_, p_ in enumerate(ps_) if not Path(p_).exists()]
            if miss_ or not ps_:
                lack.append((i, str(db[i].get("country", "")), miss_ or ["전부"], len(ps_)))
    if lack:
        print("\n⚠️ 사진이 빠진 소재:", flush=True)
        for i, c_, m_, n_ in lack:
            print(f"   {i} {c_}: {n_}장 중 {', '.join(str(x) for x in m_)}번 없음", flush=True)
        if args.require_images:
            raise SystemExit("사진이 빠진 소재가 있어 멈춥니다. '3 이미지' 탭에서 받거나, 롱폼 화면의 '이미지가 없어도 진행'을 켜세요. (--require-images)")
        print("   -> 빠진 자리는 색 카드로 들어갑니다", flush=True)

    lf_id = (max([r.get("id", 0) for r in lf_db] or [0])) + 1
    title = make_title(db, members, args.theme, args.title)
    burn = _sub.caption_mode() != "srt"

    # 2) 인트로 (사진 몽타주 + 소개 음성)
    imgs = []
    for layer_n in range(3):
        for idx in members:
            paths = B.get_visual_paths(idx, db[idx])
            if layer_n < len(paths) and Path(paths[layer_n]).exists():
                try:
                    imgs.append(R.load_sources([paths[layer_n]], "")[0][0])
                except Exception:
                    pass
    if not imgs:
        imgs = [R.placeholder(0, countries[0])]
    plan_ = load_json(BASE / "longform_plan.json", {})
    custom_ = plan_ if plan_.get("members") == members else {}
    if getattr(args, "deep_plan", None):
        custom_ = args.deep_plan
    intro_txt = (custom_.get("intro_text") or "").strip() or LS.intro_text(countries, total, [str(((recs[i].get("compare") or {}).get("right") or "")) if LS.compare_on() else "" for i in members])
    if custom_.get("intro_text"):
        print("오프닝 멘트: 직접 고친 문구 사용", flush=True)
    # 목차형 인트로: 이야기 2~10개면 기본. 처음에 무엇을 보여줄지 항목별(번호·대표 이미지·이름)로 짧게 알려 이탈을 줄인다 (plan의 intro_style="classic"이면 예전 방식)
    agenda_ = []
    if 2 <= total <= 10 and str(custom_.get("intro_style") or "agenda") not in ("classic", "slow") and not LS.IS_EN:
        _num = ["하나", "둘", "셋", "넷", "다섯", "여섯", "일곱", "여덟", "아홉", "열"]
        for k_, idx_ in enumerate(members):
            _p = B.get_visual_paths(idx_, db[idx_])
            _im = None
            for _pp in _p[:2]:
                try:
                    _im = R.load_sources([_pp], "")[0][0]
                    break
                except Exception:
                    pass
            agenda_.append({"label": (recs[idx_].get("head_short") or recs[idx_].get("title1") or db[idx_].get("country") or f"{k_ + 1}번").strip(), "img": _im if _im is not None else imgs[k_ % len(imgs)], "num": _num[k_]})
        if not custom_.get("intro_text"):
            intro_txt = (f"오늘은 {total}가지 이야기를 하나씩 보겠습니다. " + " ".join(f"{a_['num']}, {a_['label']}." for a_ in agenda_)
                         + " 끝까지 보시면 각 이야기가 어떻게 끝났는지 알게 됩니다. 시작합니다.")
    intro_rec = LS.prepare_extra("lf_intro", intro_txt) if (client or LS.enabled()) and not args.no_expand else None
    parts, durs, seg_cues = [], [], {}
    intro_path = WORK / "seg_00_intro.mp4"
    n_stage = total + 2
    R.stage("인트로", 1, n_stage)
    if agenda_:
        _lead_img = None
        try:
            _th = custom_.get("thumb") or {}
            if _th and _th.get("intro_lead"):
                make_thumbnail(db, members, title, WORK / "lead_thumb.png", thumb=_th)
                from PIL import Image as _LI
                _lead_img = _LI.open(WORK / "lead_thumb.png").convert("RGB")
        except Exception as _e:
            print(f"  인트로용 썸네일 실패: {type(_e).__name__}: {_e}", flush=True)
        intro_len = R.intro_agenda([title.split("|")[0].strip()], agenda_, intro_txt, (intro_rec or {}).get("audio"), args.channel, args.handle, args.avatar, intro_path, timing_path=(intro_rec or {}).get("timing"), lead_img=_lead_img, sent_map=custom_.get("intro_sent_map"), hook=custom_.get("intro_hook"))
    else:
        intro_len = R.intro([title.split("|")[0].strip()], total, imgs, (intro_rec or {}).get("audio"), args.channel, args.handle, args.avatar, intro_path, slow=(str(custom_.get("intro_style") or "") == "slow"), badge=custom_.get("intro_badge"))
    parts.append(intro_path)

    # 3) 챕터 카드 + 본편
    t_acc = intro_len
    chapter_starts, bg_last = [], imgs[0]
    for no, idx in enumerate(members, start=1):
        item = db[idx]
        t1, t2 = B.split_title(item)
        cp = WORK / f"seg_{no:02d}_card.mp4"
        sp = WORK / f"seg_{no:02d}.mp4"
        R.stage(f"챕터 {no}/{total} {B.safe_country(item)}", 1 + no, n_stage)
        print(f"\n== [{1 + no}/{n_stage}] 챕터 {no}/{total} {B.safe_country(item)} 합성 시작 ({time.strftime('%H:%M:%S')})", flush=True)
        card_len = R.chapter_card(no, total, str(recs[idx].get("head") or (t1 + " " + t2).strip()), recs[idx].get("sub_q") or "", imgs[(no - 1) % len(imgs)], cp, en=str(recs[idx].get("title_en") or db[idx].get("title_en") or ""))
        dur, cues, first_img = R.segment(idx, item, recs[idx], no, total, sp, args.channel, args.handle, args.avatar, burn=burn)
        bg_last = first_img
        parts += [cp, sp]
        durs.append(card_len + dur)
        seg_cues[no] = (t_acc + card_len, cues)
        t_acc += card_len + dur

    # 4) 요약 + 엔딩 (채널 표시 설정의 '요약 화면' 또는 --no-recap / LF_RECAP=0 으로 끌 수 있음)
    recap_on = bool(R.BRAND.get("recap", True)) and not args.no_recap and os.environ.get("LF_RECAP", "1") != "0" and custom_.get("recap", True) is not False
    cards_on = bool(R.BRAND.get("recap_cards", True)) and not args.no_recap_cards and os.environ.get("LF_RECAP_CARDS", "1") != "0" and custom_.get("recap_cards", True) is not False
    outro_txt, recap_len, recap_start = "", 0.0, None
    if recap_on:
        items = [(no, str(recs[idx].get("head_short") or recs[idx].get("title1") or countries[no - 1]), recs[idx].get("recap") or str(db[idx].get("topic", ""))) for no, idx in enumerate(members, start=1)]
        outro_txt = (custom_.get("outro_text") or "").strip() or LS.outro_text([x[2] for x in items])
        if custom_.get("outro_text"):
            print("엔딩 멘트: 직접 고친 문구 사용", flush=True)
        out_rec = LS.prepare_extra("lf_outro", outro_txt) if (client or LS.enabled()) and not args.no_expand else None
        rp = WORK / "seg_99_recap.mp4"
        R.stage("요약 화면", n_stage, n_stage)
        if os.environ.get("LF_RECAP_STYLE", "snapshot") == "snapshot":
            _pics = [(_a["img"] if agenda_ else imgs[k_ % len(imgs)]) for k_, _a in enumerate(agenda_ or [None] * len(members))]
            recap_len = R.recap_snapshot(items, _pics, (out_rec or {}).get("audio"), args.channel, args.handle, rp, key_phrase=custom_.get("outro_key"))
        else:
          recap_len = R.recap_screen(items, bg_last, (out_rec or {}).get("audio"), args.channel, args.handle, args.avatar, rp, cards=cards_on, text=outro_txt, timing_path=(out_rec or {}).get("timing"), key_phrase=custom_.get("outro_key"))
        parts.append(rp)
        recap_start = t_acc
    else:
        print("요약 화면 꺼짐: 마지막 챕터에서 바로 끝납니다", flush=True)

    # 5) 합치기 + 설명/썸네일/자막
    out_mp4 = OUT / f"longform_{lf_id:03d}.mp4"
    concat(parts, out_mp4)
    if os.environ.get("LF_BGM", "1") != "0":
        try:      # 배경음악: 섹션별 분위기(mood)에 맞춰 합성해 내레이션 아래에 깐다 (심층편 대본의 mood 값, 없으면 잔잔한 기본)
            import lf_bgm as BGM
            moods = []
            _src = getattr(args, "deep_src", None)
            if _src is not None:
                import deep as _D
                moods = [str(s_.get("mood") or "") for s_ in ((_D.load().get(str(_src)) or {}).get("sections") or [])]
            tl, tt = [(0.0, intro_len, "mystery")], intro_len
            for k_, d_ in enumerate(durs):
                tl.append((tt, tt + d_, (moods[k_] if k_ < len(moods) and moods[k_] else "mystery")))
                tt += d_
            if recap_start is not None:
                tl.append((tt, tt + recap_len + 5, "relief"))
            tot_ = max(b for _, b, _ in tl) + 1
            wav_ = WORK / "bgm.wav"
            BGM.make(tot_, tl, wav_)
            mixed_ = WORK / "with_bgm.mp4"
            BGM.mix_into(out_mp4, wav_, mixed_, rel_db=float(os.environ.get("LF_BGM_REL_DB", "11") or 11))
            shutil.move(str(mixed_), str(out_mp4))
            print(f"배경음악 합성: {' > '.join(m for _, _, m in tl)}", flush=True)
        except Exception as e_:
            print(f"배경음악 건너뜀: {type(e_).__name__}: {e_}", flush=True)
    desc = make_description(db, members, durs, intro_len, title, extra=([(recap_start, "요약" if not IS_EN else "Recap")] if recap_start is not None else None), names={i: str(recs[i].get("head") or "").strip() for i in members if recs.get(i) and str(recs[i].get("head") or "").strip()} if isinstance(recs, dict) else None)
    if clips_on:
        try:
            import longform_clips as LC
            cl_ = LC.credit_lines(list(recs.values()))
            if cl_:
                desc += "\n\n" + "\n".join(cl_)
        except Exception:
            pass
    (OUT / f"longform_{lf_id:03d}.txt").write_text(f"{title}\n\n{desc}\n", encoding="utf-8")
    _fc = getattr(make_description, "full_credits", "")
    if _fc:   # 설명란이 5000바이트를 넘어 짧게 줄였을 때: 링크가 있는 전체 출처를 고정 댓글용으로 저장 (댓글은 10000자까지)
        _parts, _cur = [], ""
        for _ln in _fc.split("\n"):          # 댓글 1개는 10000자 제한 -> 9000자 안팎으로 나눠 '댓글 1/2' 식으로 저장
            if len(_cur) + len(_ln) + 1 > 9000 and _cur:
                _parts.append(_cur)
                _cur = ""
            _cur += _ln + "\n"
        if _cur:
            _parts.append(_cur)
        _head = "Photo credits (full links)" if IS_EN else "사진 출처 전체 (원본 링크 포함)"
        _txt = "\n\n".join((f"===== {'Comment' if IS_EN else '고정 댓글'} {i + 1}/{len(_parts)} =====\n" if len(_parts) > 1 else "") + _head + ":\n" + p_
                            for i, p_ in enumerate(_parts))
        (OUT / f"longform_{lf_id:03d}_credits.txt").write_text(_txt, encoding="utf-8")
        print(f"설명란이 길어 사진 출처를 줄였습니다 -> 전체 출처는 longform_{lf_id:03d}_credits.txt (고정 댓글에 붙여넣기)", flush=True)
    try:
        (OUT / f"longform_{lf_id:03d}_scenario.txt").write_text("\n\n".join(LS.scenario_text(db[i], recs[i], n) for n, i in enumerate(members, 1)), encoding="utf-8")
    except Exception:
        pass
    try:   # 디스코드 등으로 읽기 쉬운 대본 (오프닝 + 챕터별 나레이션 + 엔딩)
        sl_ = [f"[제목] {title}", "", "[오프닝]", intro_txt, ""]
        for n_, i in enumerate(members, 1):
            sl_ += [f"[{n_}. {DISP(db[i].get('country', ''))}] {db[i].get('topic', '')}", recs[i].get("narration", ""), ""]
        if outro_txt:
            sl_ += ["[엔딩]", outro_txt]
        (OUT / f"longform_{lf_id:03d}_script.txt").write_text("\n".join(sl_), encoding="utf-8")
    except Exception:
        pass
    make_thumbnail(db, members, title, OUT / f"longform_{lf_id:03d}.png", thumb=custom_.get("thumb"))
    chunks, n_no = [], 1
    for no in sorted(seg_cues):
        off, cs = seg_cues[no]
        chunks.append("\n".join(f"{n_no + k}\n{_sub._srt_time(a_ + off)} --> {_sub._srt_time(b_ + off)}\n{tx}\n" for k, (a_, b_, tx) in enumerate(cs)))
        n_no += len(cs)
    (OUT / f"longform_{lf_id:03d}.srt").write_text("\n".join(c for c in chunks if c), encoding="utf-8")
    total_len = intro_len + sum(durs) + recap_len
    lf_db.append({
        "id": lf_id, "mode": args.mode, "theme": args.theme, "members": members, "title": title, "style": "rich",
        "expanded": bool(client), "clips": clips_on, "description": desc, "duration_sec": round(total_len, 1),
        "video": str(out_mp4.name), "status": "video_done", "created_at": datetime.now(timezone.utc).isoformat(),
        **({"deep_of": args.deep_src, "members": [args.deep_src]} if getattr(args, "deep_src", None) is not None else {}),
    })
    with open(LF_DB, "w", encoding="utf-8") as f:
        json.dump(lf_db, f, ensure_ascii=False, indent=2)
    shutil.rmtree(WORK, ignore_errors=True)
    if R.MISSING:
        print("\n⚠️ 사진이 색 카드로 대신 들어간 챕터: " + ", ".join(f"{i} {c_} ({r_}/{n_}장)" for i, c_, r_, n_ in R.MISSING), flush=True)
    print(f"\n완료: {out_mp4} ({total_len / 60:.1f}분, {time.time() - t0:.0f}초 걸림)")
    print(f"제목: {title}")


def run_deep(args, db, lf_db):
    """심층편: 소재 1개 -> 소주제 섹션 대본 -> 가상 소재로 붙여 롱폼 파이프라인 실행 -> 정리"""
    import deep as D
    import longform_script as LS
    src_l = parse_indexes(args.indexes)
    if len(src_l) != 1:
        raise SystemExit("심층편은 소재 번호를 1개만 넣어 주세요 (예: --indexes 117)")
    src = src_l[0]
    if not (0 <= src < len(db)):
        raise SystemExit(f"소재 번호 {src} 가 없습니다")
    item = db[src]
    if not str(item.get("narration", "")).strip():
        raise SystemExit(f"소재 {src} 에 쇼츠 대본이 없습니다. 먼저 대본을 만드세요.")
    n = max(3, min(8, int(args.sections)))
    _cur = D.load().get(str(src)) or {}
    if _cur.get("manual") and not args.regen:   # 직접 구성한 섹션은 개수·내용을 그대로 쓴다
        n = max(3, min(12, len(_cur.get("sections") or [])))
    minutes = max(5.0, min(12.0, float(args.minutes)))
    print(f"심층편: [{src}] {DISP(item.get('country', ''))} - {item.get('topic', '')} / 소주제 {n}개 · 목표 약 {minutes:g}분", flush=True)
    if args.dry_run:
        return
    if not LS.enabled():
        raise SystemExit("심층편은 AI 대본이 필요합니다 (GROQ_API_KEY 확인)")
    client, models = LS.client_models()
    only = set(parse_indexes(args.only)) if args.only else set()   # 섹션 번호(1부터)
    force = set(range(1, n + 1)) if (args.regen and not only) else (only or None)
    dstyle = getattr(args, "deep_style", "story")
    data = D.generate(client, models, src, item, n=n, minutes=minutes, instruction=args.instruction, only=force, style=dstyle)
    OUT.mkdir(exist_ok=True)
    (BASE / "longform_plan.txt").write_text(D.script_text(src, item, data), encoding="utf-8")
    if args.plan_only or args.preview == "script":
        tot = sum(len(s.get("narration", "")) for s in data["sections"])
        print(f"\n심층편 대본 준비 완료: 섹션 {len(data['sections'])}개 · {tot}자 (약 {tot / (14.5 if IS_EN else 6.7) / 60:.1f}분). 확인/수정한 뒤 '심층편 만들기'를 누르세요.", flush=True)
        return
    if args.dry_run:
        return
    new = D.materialize(src, data)
    try:
        db = load_json(BASE / "facts_db.json", db)
        args.deep_src = src
        args.deep_plan = {"intro_text": data.get("intro_text") or D.intro_text(item, len(new), IS_EN, dstyle),
                          "outro_text": data.get("outro_text") or D.outro_text([s.get("recap", "") for s in data["sections"]], IS_EN, dstyle, cards=(data.get("recap_cards", True) is not False and getattr(args, "no_recap_cards", False) is False)),
                          **{k: data[k] for k in ("recap", "recap_cards", "thumb", "intro_style", "intro_badge", "outro_key") if k in data}}
        args.title = args.title or data.get("video_title") or D.title(item, minutes, IS_EN, dstyle)
        args.min = 1
        args.mode = "manual"
        args.theme = ""
        return run_rich(args, db, lf_db, new)
    finally:
        k = D.cleanup()
        print(f"심층편 임시 소재 {k}개 정리", flush=True)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="쇼츠를 묶어 가로 롱폼 만들기")
    ap.add_argument("--mode", choices=["auto", "manual"], default="auto")
    ap.add_argument("--indexes", default="", help="manual: 소재 번호 (예: 109,110,115-118)")
    ap.add_argument("--theme", default="", help="auto: 분야/주제/나라 키워드 (비우면 번호순)")
    ap.add_argument("--count", type=int, default=6, help="auto: 묶을 개수")
    ap.add_argument("--start", type=int, default=0, help="auto: 이 번호 이상만 후보")
    ap.add_argument("--title", default="", help="제목 직접 지정 (비우면 자동)")
    ap.add_argument("--min", type=int, default=MIN_N)
    ap.add_argument("--max", type=int, default=MAX_N)
    ap.add_argument("--channel", default="채널명")
    ap.add_argument("--handle", default="@handle")
    ap.add_argument("--avatar", default="avatar.png")
    ap.add_argument("--style", choices=["rich", "classic"], default=os.environ.get("LF_STYLE", "rich"),
                    help="rich: 풀스크린 사진+챕터 카드+키워드+비교 카드+인트로/요약 (기본) / classic: 예전 화면(오른쪽 흰 패널)")
    ap.add_argument("--no-expand", action="store_true", help="rich 인데 확장 대본을 쓰지 않고 쇼츠 대본/음성을 그대로 사용")
    ap.add_argument("--regen", action="store_true", help="저장된 확장 대본이 있어도 다시 만든다")
    ap.add_argument("--plan-only", action="store_true", help="대본/시나리오만 만들고 끝 (음성/영상 안 만듦). 결과: longform_scripts.json, longform_plan.json/.txt")
    ap.add_argument("--instruction", default="", help="--only(없으면 전체) 소재 대본을 이 지시를 반영해 다시 씀 (예: 한국과 비교를 더 자세히)")
    ap.add_argument("--only", default="", help="--regen/--instruction 을 적용할 소재 번호 (비우면 전체)")
    ap.add_argument("--resync", action="store_true", help="--only 소재의 (고친) 나레이션은 두고 키워드/비교 카드/요약/영상 검색어만 그 글에 맞게 다시 만든다")
    ap.add_argument("--fill-images", action="store_true", help="빠진 사진은 합성 전에 Pixabay/Commons에서 받아 채운다 (GitHub Actions 기본, 환경변수 LF_FILL_IMAGES=1)")
    ap.add_argument("--require-images", action="store_true", help="사진이 빠진 챕터가 있으면 합성 전에 멈춘다 (UI 기본)")
    ap.add_argument("--clips", action="store_true", help="스톡 영상(Pexels/Pixabay) B-roll을 일부 장면에 사용 (PEXELS_API_KEY 또는 PIXABAY_API_KEY 필요)")
    ap.add_argument("--exclude", default="", help="자동/수동으로 고른 소재에서 뺄 번호 (예: 12,15)")
    ap.add_argument("--add", default="", help="꼭 넣을 소재 번호 (예: 20,21). auto 개수에 포함되고 목록 끝에 붙습니다")
    ap.add_argument("--arrange", action="store_true", help="소재 순서를 흐름에 맞게 자동 배치 (맨 앞에 가장 재밌는 소재, 중간에 흐름 유지용, 분야/나라가 이어지지 않게). auto 모드는 기본으로 적용")
    ap.add_argument("--no-arrange", action="store_true", help="auto 모드에서도 번호순 그대로 쓴다")
    ap.add_argument("--relink", action="store_true", help="챕터 순서가 바뀐 뒤 마지막 연결 문장을 새 순서에 맞게 다시 쓴다 (순서가 바뀐 건 자동으로도 감지)")
    ap.add_argument("--no-compare", action="store_true", help="비교 카드를 쓰지 않는다 (저장된 비교 카드가 있어도 화면·오프닝 멘트에 넣지 않음)")
    ap.add_argument("--no-recap-cards", action="store_true", help="요약 화면은 두되 챕터별 요약 카드는 표시하지 않고 엔딩 멘트 음성만 낸다")
    ap.add_argument("--no-recap", action="store_true", help="마지막 요약 화면(+엔딩 멘트)을 만들지 않는다")
    ap.add_argument("--deep-style", choices=["topic", "story"], default="story", help="심층편 방식: story(서사형, 기본) / topic(소주제 나열)")
    ap.add_argument("--deep", action="store_true", help="심층편: --indexes 의 소재 1개를 소주제 여러 개로 나눠 긴 영상 1편으로 만든다")
    ap.add_argument("--sections", type=int, default=5, help="심층편 소주제 개수 (3~8)")
    ap.add_argument("--minutes", type=float, default=8.0, help="심층편 목표 길이(분, 5~12)")
    ap.add_argument("--dry-run", action="store_true", help="고른 소재만 보여주고 끝")
    ap.add_argument("--preview", choices=["script", "images", "voice", "cuts", "thumb"], default="",
                    help="영상은 안 만들고 한 단계만 미리 보기: script=대본·시나리오, images=장면 사진(빠진 건 받아 채움), voice=대본+음성 mp3, cuts=컷 시트+후보 사진 시트")
    args = ap.parse_args()
    try:        # 비교 카드 전체 끄기: --no-compare, 채널 표시 설정, 또는 환경변수 LF_COMPARE=0
        import longform_render as _R0
        if args.no_compare or not _R0.BRAND.get("compare", True):
            os.environ["LF_COMPARE"] = "0"
    except Exception:
        pass
    global EST_SCALE
    if args.style == "rich" and not args.no_expand and os.environ.get("GROQ_API_KEY", "").strip() and os.environ.get("LF_EXPAND", "1") != "0":
        EST_SCALE = 2.2

    db = load_json(BASE / "facts_db.json", [])
    lf_db = load_json(LF_DB, [])
    if args.deep:
        return run_deep(args, db, lf_db)
    members = select_members(db, lf_db, args.mode, args.indexes, args.theme, args.count, args.start,
                             args.min, args.max, exclude=parse_indexes(args.exclude), add=parse_indexes(args.add))
    if args.arrange or (args.mode == "auto" and not args.no_arrange and os.environ.get("LF_ARRANGE", "1") != "0"):
        _before = list(members)
        members = order_members(db, members)
        if members != _before:
            print("순서 자동 배치(재미 순): " + " → ".join(str(i) for i in members), flush=True)
    total_est = sum(est_seconds(db[i]) for i in members)
    print(f"롱폼 소재 {len(members)}개 (예상 약 {total_est / 60:.1f}분): " +
          ", ".join(f"{i} {DISP(db[i].get('country', ''))}" for i in members), flush=True)
    prev_lines = [f"제목(안): {make_title(db, members, args.theme, args.title)}", f"소재 {len(members)}개 · 예상 약 {total_est / 60:.1f}분", ""]
    for n_, i in enumerate(members, 1):
        it_ = db[i]
        line_ = f"{n_}. [{i}] {DISP(it_.get('country', ''))} - {_topic(i, it_)}  (약 {est_seconds(it_) / 60:.1f}분)"
        print("  " + line_, flush=True)
        prev_lines += [line_, "   " + " ".join(str(it_.get("narration", "")).split()), ""]
    if args.dry_run:
        (OUT / "longform_preview.txt").parent.mkdir(exist_ok=True)
        (OUT / "longform_preview.txt").write_text("\n".join(prev_lines), encoding="utf-8")
        return
    if args.preview == "thumb":     # 썸네일만 다시 만들기 (사진은 빠진 것만 받아 채움)
        OUT.mkdir(exist_ok=True)
        for idx in members:
            _mine(db, idx)
            run_py("fetch_images.py", "--index", str(idx))
        db = load_json(BASE / "facts_db.json", db)
        for idx in members:
            _mine(db, idx)
        title_ = make_title(db, members, args.theme, args.title)
        make_thumbnail(db, members, title_, OUT / "preview_thumb.png")
        print(f"썸네일 다시 만들기 완료: {title_}", flush=True)
        return
    if args.style == "rich":
        return run_rich(args, db, lf_db, members)

    OUT.mkdir(exist_ok=True)
    WORK.mkdir(exist_ok=True)
    t0 = time.time()
    # 1) 재료 (음성/이미지) 다시 만들기
    ready = []
    for idx in members:
        print(f"\n== 재료 준비 {idx} {db[idx].get('country', '')}", flush=True)
        prepare_assets(idx)
        db = load_json(BASE / "facts_db.json", db)   # 자식 프로세스가 갱신한 경로 반영
        ap_ = db[idx].get("audio_path_v2")
        if ap_ and Path(ap_).exists():
            ready.append(idx)
        else:
            print(f"  !! {idx}: 음성이 없어 롱폼에서 제외합니다")
    if len(ready) < args.min:
        raise SystemExit(f"음성이 준비된 소재가 {len(ready)}개뿐이라 롱폼을 만들 수 없습니다 (최소 {args.min}개).")
    members = ready

    # 2) 조각 영상
    lf_id = (max([r.get("id", 0) for r in lf_db] or [0])) + 1
    title = make_title(db, members, args.theme, args.title)
    parts, durations = [], []
    intro_path = WORK / "seg_00_intro.mp4"
    sub = (f"{len(members)} stories" if IS_EN else f"{len(members)}가지 이야기")
    intro_len = build_intro([title.split("|")[0].strip()], sub, intro_path, args.channel, args.handle, args.avatar)
    parts.append(intro_path)
    for no, idx in enumerate(members, start=1):
        p = WORK / f"seg_{no:02d}.mp4"
        durations.append(build_segment(idx, db[idx], no, len(members), p, args.channel, args.handle, args.avatar))
        parts.append(p)

    # 3) 이어 붙이기 + 제목/설명/썸네일
    out_mp4 = OUT / f"longform_{lf_id:03d}.mp4"
    concat(parts, out_mp4)
    desc = make_description(db, members, durations, intro_len, title)
    (OUT / f"longform_{lf_id:03d}.txt").write_text(f"{title}\n\n{desc}\n", encoding="utf-8")
    make_thumbnail(db, members, title, OUT / f"longform_{lf_id:03d}.png")
    if True:
        import subtitles as _sub
        t_off, n_no, chunks = intro_len, 1, []
        for no, dur in enumerate(durations, start=1):
            cs = SEG_CUES.get(no, [])
            chunks.append(_sub.to_srt(cs, offset=t_off, start_no=n_no))
            n_no += len(cs)
            t_off += dur
        (OUT / f"longform_{lf_id:03d}.srt").write_text("\n".join(c for c in chunks if c), encoding="utf-8")
        print(f"자막 파일(SRT): longform_{lf_id:03d}.srt")

    lf_db.append({
        "id": lf_id, "mode": args.mode, "theme": args.theme, "members": members, "title": title,
        "description": desc, "duration_sec": round(intro_len + sum(durations), 1),
        "video": str(out_mp4.name), "status": "video_done",
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    with open(LF_DB, "w", encoding="utf-8") as f:
        json.dump(lf_db, f, ensure_ascii=False, indent=2)
    shutil.rmtree(WORK, ignore_errors=True)
    print(f"\n완료: {out_mp4} ({(intro_len + sum(durations)) / 60:.1f}분, {time.time() - t0:.0f}초 걸림)")
    print(f"제목: {title}")


if __name__ == "__main__":
    main()
