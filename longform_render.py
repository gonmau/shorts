# -*- coding: utf-8 -*-
"""롱폼(16:9) 새 화면: 사진을 화면 전체에 쓰고(천천히 확대/이동), 번호/나라/채널은 작은 표시로, 자막은 아래 가운데,
핵심 키워드 팝업, 비교 카드, 챕터 카드, 인트로(사진 몽타주), 마지막 요약 화면을 만든다.
build_longform.py 의 --style rich (기본) 에서 쓴다. (옛 'ppt 같은' 화면은 --style classic)"""
import json
import os
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps
import textfix  # noqa: F401  (글꼴에 없는 하이픈 등을 네모칸 대신 안전한 글자로)

W, H = 1920, 1080
FPS = 24
PURPLE = (56, 189, 248)   # 하늘색 (예전 분홍/보라 대신. 변수 이름은 그대로)
YELLOW = (255, 226, 0)
INK = (14, 14, 22)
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

IS_EN = _detect_en(Path(__file__).resolve().parent)
import ko_text as KT  # noqa: E402
_dc = (lambda x: str(x or "")) if IS_EN else KT.disp_country   # 화면에 보이는 나라 이름은 한국어 표기로
CAP_IMG_H = 190
CAP_W = 1560
L = {  # 화면 글자
    "recap": "Recap" if IS_EN else "오늘의 요약",
    "stories": (lambda n: f"{n} stories") if IS_EN else (lambda n: f"{n}가지 이야기"),
    "sub": "Subscribe · Like" if IS_EN else "구독 · 좋아요",
    "chapter": "Chapter" if IS_EN else "챕터",
}


# ---------------------------------------------------------------- 기본 도구
def font(size, bold=True):
    import build_video as B
    from PIL import ImageFont
    fp = B.find_font(size, bold=bold)
    return ImageFont.truetype(fp, size) if fp else ImageFont.load_default()


def new_layer():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def arr(im):
    return np.asarray(im, dtype=np.uint8).copy()


BRAND_FILE = Path(__file__).resolve().parent / "longform_brand.json"
BRAND_DEFAULT = {"channel": "", "handle": "", "avatar": "", "hud": True, "hud_avatar": True, "hud_name": True, "hud_handle": True,
                 "hud_text": "", "hud_pill": True, "intro_logo": True, "intro_name": True, "cta": "", "recap": True, "recap_cards": True, "compare": True}


def load_brand():
    """longform_brand.json (UI '채널 표시' 설정). 없거나 깨져도 기본값"""
    b = dict(BRAND_DEFAULT)
    try:
        b.update({k: v for k, v in json.loads(BRAND_FILE.read_text(encoding="utf-8")).items() if k in BRAND_DEFAULT})
    except Exception:
        pass
    return b


BRAND = load_brand()


def avatar_file(path=None):
    """쓸 채널 이미지 파일: 설정한 이미지 > 인자 > channel_avatar.png > avatar.png (코드 폴더/현재 폴더). 없으면 None"""
    base = Path(__file__).resolve().parent
    for c in (BRAND.get("avatar"), path, "channel_avatar.png", "avatar.png"):
        if not c:
            continue
        for q in (Path(c), base / c):
            if q.is_file():
                return str(q)
    return None


def avatar(path, size, label=""):
    f_ = avatar_file(path)
    if f_:
        try:
            im = ImageOps.fit(Image.open(f_).convert("RGB"), (size, size), Image.Resampling.LANCZOS)
        except Exception:
            f_ = None
    if not f_:        # 이미지가 없으면 파란 원 대신 채널 이름 첫 글자를 넣은 그라데이션 원
        im = Image.new("RGB", (size, size))
        px = np.zeros((size, size, 3), np.uint8)
        for c_, (a_, b_) in enumerate(zip((120, 70, 230), (60, 110, 255))):
            px[..., c_] = np.linspace(a_, b_, size)[:, None]
        im = Image.fromarray(px)
        ch = (str(label or BRAND.get("channel") or "?").strip() or "?")[0].upper()
        d_ = ImageDraw.Draw(im)
        ft = font(int(size * 0.55))
        tw = d_.textlength(ch, font=ft)
        d_.text(((size - tw) / 2, size * 0.14), ch, font=ft, fill="white")
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    out = im.convert("RGBA")
    out.putalpha(mask.resize((size, size), Image.Resampling.LANCZOS))
    return out


def fit_lines(d, text, width, start, min_size, max_lines, bold=True):
    """글자 크기를 줄여 가며 width 안에 max_lines 줄로 들어가는 (폰트, 줄 목록)"""
    for size in range(start, min_size - 1, -2):
        f = font(size, bold)
        lines, cur = [], ""
        for w in str(text).split():
            t = w if not cur else cur + " " + w
            if cur and d.textlength(t, font=f) > width:
                lines.append(cur)
                cur = w
            else:
                cur = t
        if cur:
            lines.append(cur)
        if len(lines) <= max_lines and all(d.textlength(x, font=f) <= width for x in lines):
            return f, lines
    f = font(min_size, bold)
    return f, [str(text)]


def rrect(layer, box, r, fill):
    ImageDraw.Draw(layer).rounded_rectangle(box, radius=r, fill=fill)


def text_c(d, cx, y, text, f, fill, stroke=0):
    tw = d.textlength(text, font=f)
    d.text((cx - tw / 2, y), text, font=f, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))


def exact_audio(path):
    """음성 파일의 '진짜' 길이를 쓰기 위해 wav로 풀어서 쓴다. edge-tts 등 mp3는 헤더 길이가 실제보다 짧게 읽혀
    (moviepy가 그 길이만큼만 쓰면) 문장 끝/인사말이 잘리는 일이 있다. 임시 폴더에 캐시."""
    import hashlib
    import shutil
    import subprocess
    import tempfile
    p = Path(path)
    try:
        key = hashlib.md5(f"{p.resolve()}|{p.stat().st_mtime_ns}|{p.stat().st_size}".encode()).hexdigest()[:16]
        out = Path(tempfile.gettempdir()) / "lf_wav" / f"{key}.wav"
        if out.exists() and out.stat().st_size > 1000:
            return str(out)
        out.parent.mkdir(exist_ok=True)
        exe = shutil.which("ffmpeg")
        if not exe:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        r = subprocess.run([exe, "-y", "-loglevel", "error", "-i", str(p), "-ar", "44100", "-ac", "2", str(out)], capture_output=True)
        if r.returncode == 0 and out.exists() and out.stat().st_size > 1000:
            return str(out)
    except Exception:
        pass
    return str(p)


def silent(seconds):
    from moviepy.editor import AudioClip
    return AudioClip(lambda t: np.zeros((np.size(t), 2)) if np.ndim(t) else np.zeros(2), duration=seconds, fps=44100)


def padded_audio(audio, dur, start):
    """음성을 start초에 시작해 전체 길이를 dur로 맞춘 오디오 (뒤는 무음). 그냥 set_start 만 하면 시작이 밀리지 않고 길이도 어긋나
    이어붙일 때 앞 구간 음성이 잘리거나 소리가 먼저 나올 수 있다."""
    from moviepy.editor import CompositeAudioClip
    comp = CompositeAudioClip([silent(dur), audio.set_start(start)]).set_duration(dur)
    comp.fps = 44100
    return comp


MISSING = []          # (소재 번호, 나라, 실제 사진 수, 필요한 수) - 사진이 빠진 챕터 기록 (build_longform 이 끝에 알려줌)

STAGE = {"label": "", "n": 0, "total": 0}   # build_longform 이 진행 단계를 알려준다 (진행률 표시용)


def stage(label, step=None, total=None):
    STAGE["label"] = label
    if step is not None:
        STAGE["n"] = step
    if total is not None:
        STAGE["total"] = total


def _progress_logger(label):
    """moviepy 합성 중 10%마다 한 줄씩 진행률을 출력한다 (창이 멈춘 것처럼 보이지 않게)"""
    try:
        from proglog import ProgressBarLogger
    except Exception:
        return None
    import time as _t

    class P(ProgressBarLogger):
        def __init__(self):
            super().__init__()
            self.last, self.t0 = -1, _t.time()

        def bars_callback(self, bar, attr, value, old_value=None):
            if bar != "t" or attr != "index":
                return
            tot = max(1, self.bars[bar].get("total") or 1)
            pct = int(value * 100 / tot)
            if pct // 10 > self.last // 10 or (pct >= 100 and self.last < 100):
                self.last = pct
                el = _t.time() - self.t0
                eta = (el / max(value, 1) * (tot - value)) if value > 5 else 0
                n, total = STAGE["n"], STAGE["total"]
                head = f"[{n}/{total}] " if total else ""
                print(f"    ⏳ {head}{label} 렌더링 {pct}%" + (f" (남은 시간 약 {int(eta // 60)}분 {int(eta % 60)}초)" if eta > 5 and pct < 100 else ""), flush=True)
    return P()


def write_clip(clip, path, label=None):
    clip.write_videofile(str(path), fps=FPS, codec="libx264", audio_codec="aac", audio_fps=44100, preset="fast", threads=4,
                         ffmpeg_params=["-pix_fmt", "yuv420p", "-ac", "2"], logger=_progress_logger(label or STAGE["label"] or Path(path).stem))


def close_all(*cs):
    for c in cs:
        try:
            c.close()
        except Exception:
            pass


def placeholder(n, label):
    im = Image.new("RGB", (W, H))
    px = np.zeros((H, W, 3), np.uint8)
    base = [(70, 90, 200), (200, 80, 120), (40, 150, 140), (200, 140, 40), (110, 70, 190), (60, 130, 200)][n % 6]
    for c in range(3):
        px[..., c] = np.linspace(base[c] * 0.45, base[c], H)[:, None]
    im = Image.fromarray(px)
    d = ImageDraw.Draw(im)
    text_c(d, W // 2, H // 2 - 60, label[:30], font(120), (255, 255, 255), 3)
    return im


def load_sources(paths, label):
    """장면 이미지 -> 16:9 PIL 목록 (없거나 깨진 장면은 색 카드). (목록, 실제 사진 수)"""
    out, real = [], 0
    for n, p in enumerate(paths):
        try:
            if Path(p).exists():
                with Image.open(p) as im:
                    out.append(ImageOps.fit(im.convert("RGB"), (W, H), Image.Resampling.LANCZOS, centering=(0.5, 0.4)))
                real += 1
                continue
        except Exception as e:
            print(f"  이미지 읽기 실패 -> 색 카드: {p} ({e})", flush=True)
        out.append(placeholder(n, label))
    if not out:
        out.append(placeholder(0, label))
    return out, real


def motion_clip(srcs, dur, starts=None, zoom=0.10, xfade=0.5, scene_texts=None):
    """scene_texts(장면별 대사)가 있으면 camera.py 가 장면 내용에 맞는 카메라 무빙(줌·팬·틸트·펀치인·핸드헬드)을 고른다"""
    import build_video as B
    c = B.make_image_box_clip(srcs, dur, zoom=zoom, xfade=xfade, starts=starts, scene_texts=scene_texts)
    return c.set_position((0, 0))


def scene_texts_for(starts, dur, sents, sent_time):
    """장면(starts 시각 구간)마다 그 구간에 들어가는 문장들을 이어 붙인 글 -> 카메라 무빙 선택용"""
    ends = list(starts[1:]) + [dur]
    out = []
    for k, (a, b) in enumerate(zip(starts, ends)):
        got = [sents[j - 1] for j in range(1, len(sents) + 1) if a - 0.05 <= sent_time(j) < b - 0.05]
        if not got:      # 구간에 시작하는 문장이 없으면 그 구간을 덮는 문장
            j = max([j for j in range(1, len(sents) + 1) if sent_time(j) <= a] or [1])
            got = [sents[j - 1]]
        out.append(" ".join(got))
    return out


_VID = {}


def _vid_frame(path, t):
    """스톡 영상 한 프레임 (16:9로 채움). 짧으면 반복. 읽기 실패하면 None"""
    try:
        from moviepy.editor import VideoFileClip
        c = _VID.get(path)
        if c is None:
            c = _VID[path] = VideoFileClip(str(path), audio=False)
        d = max(0.5, float(c.duration) - 0.6)
        tt = 0.3 + (t % d)
        im = Image.fromarray(c.get_frame(min(tt, c.duration - 0.05)))
        return ImageOps.fit(im.convert("RGB"), (W, H), Image.Resampling.BILINEAR, centering=(0.5, 0.5))
    except Exception:
        return None


def close_videos():
    for c in list(_VID.values()):
        close_all(c)
    _VID.clear()


def hybrid_bg(entries, dur, starts, zoom=0.10, xfade=0.5, scene_texts=None):
    """entries: [("img", PIL, 번호) | ("vid", 경로)] 가 starts 시각에 바뀌는 배경. 사진은 확대/이동(장면 내용에 맞춘 카메라 무빙), 영상은 그대로 재생"""
    import build_video as B
    from moviepy.editor import VideoClip
    n = len(entries)
    ends = list(starts[1:]) + [dur]
    motions = None
    if scene_texts is not None:
        import camera as CAM
        if CAM.smart():
            motions = CAM.plan([scene_texts[k] if k < len(scene_texts) else "" for k in range(n)], [ends[k] - starts[k] for k in range(n)])
            print("카메라 무빙: " + ", ".join(f"{k + 1}:{m['name']}" + ("(영상)" if entries[k][0] == "vid" else "") for k, m in enumerate(motions)), flush=True)

    def one(i, local, sd):
        e = entries[i]
        if e[0] == "vid":
            im = _vid_frame(e[1], local)
            if im is not None:
                return im
            return Image.new("RGB", (W, H), (20, 20, 30))
        return B.render_motion_frame(e[1], e[2], min(local / max(sd, 0.01), 1.0), zoom, motions[i] if motions else None)

    def frame(t):
        i = n - 1
        for k in range(n):
            if t < ends[k]:
                i = k
                break
        sd = max(ends[i] - starts[i], 0.01)
        local = t - starts[i]
        xf = min(max(xfade, 0.0), sd * 0.4)
        cur = one(i, local, sd)
        if i > 0 and xf > 0 and local < xf:
            psd = max(ends[i - 1] - starts[i - 1], 0.01)
            prev = one(i - 1, (ends[i - 1] - starts[i - 1]) + local, psd)
            cur = Image.blend(prev, cur, B._smooth(local / xf))
        return np.asarray(cur, dtype=np.uint8)
    return VideoClip(frame, duration=dur).set_position((0, 0))


# ---------------------------------------------------------------- 항상 보이는 표시 (HUD)
def _hud_channel(im, d, channel, handle, av_path):
    # 오른쪽 위: 채널 (이름 / 주소 / 이미지를 각각 켜고 끄고, 문구도 바꿀 수 있음 - UI '채널 표시')
    if BRAND.get("hud", True):
        show_av = BRAND.get("hud_avatar", True)
        if BRAND.get("hud_text"):
            name = str(BRAND["hud_text"]).strip()
        else:
            name = "  ".join(x for x in (channel if BRAND.get("hud_name", True) else "", handle if BRAND.get("hud_handle", True) else "") if x).strip()
        f2 = font(30, False)
        tw = d.textlength(name, font=f2) if name else 0
        right = W - 56
        left = right - (64 if show_av else 0) - ((16 if show_av else 0) + tw if name else 0)
        if BRAND.get("hud_pill", True) and (name or show_av):
            rrect(im, (int(left) - 22, 40, right + 18, 128), 44, (8, 8, 14, 150))
            d = ImageDraw.Draw(im)
        if show_av:
            av = avatar(av_path, 64, channel)
            im.paste(av, (right - 64, 52), av)
        if name:
            d.text((left, 66), name, font=f2, fill=(255, 255, 255, 240), stroke_width=2, stroke_fill=(0, 0, 0))


def make_hud(no, total, head, channel, handle, av_path, credit, en="", part="all"):
    """part: all=전부, base=채널 표시 뺀 것, pill=채널 표시만(영상 첫머리에만 얹는 용)"""
    ys = np.arange(H)
    bottom = np.clip((ys - (H - 430)) / 430.0, 0, 1) ** 1.6 * 205
    top = np.clip((230 - ys) / 230.0, 0, 1) ** 1.4 * 150
    base = np.zeros((H, W, 4), np.uint8)
    base[..., 3] = np.maximum(bottom, top)[:, None].astype(np.uint8)
    if part == "pill":
        base[..., 3] = 0
    im = Image.fromarray(base, "RGBA")
    d = ImageDraw.Draw(im)
    if part == "pill":
        _hud_channel(im, d, channel, handle, av_path)
        return im
    # 왼쪽 위: 번호 / 나라
    nf, sf, cf = font(60), font(34, False), font(46)
    d.ellipse((56, 44, 56 + 104, 44 + 104), fill=PURPLE)
    d.text((56 + 52, 44 + 52), f"{no}", font=nf, fill="white", anchor="mm")      # 원 정중앙
    d.text((184, 50), f"{no} / {total}", font=sf, fill=(235, 235, 245), stroke_width=2, stroke_fill=(0, 0, 0))
    hf, hl = fit_lines(d, str(head or ""), 900, 44, 28, 1)
    d.text((184, 92), hl[0], font=hf, fill="white", stroke_width=3, stroke_fill=(0, 0, 0))
    if str(en or "").strip():       # 한글 제목 밑에 작게 영어 (다국어 시청자용)
        ef, el = fit_lines(d, str(en).strip(), 900, 28, 20, 1, bold=False)
        d.text((186, 92 + hf.getmetrics()[0] + hf.getmetrics()[1] + 4), el[0], font=ef, fill=(235, 235, 245, 235), stroke_width=2, stroke_fill=(0, 0, 0))
    if part != "base":
        _hud_channel(im, d, channel, handle, av_path)
        d = ImageDraw.Draw(im)
    # 아래: 진행 막대 + 사진 출처
    d.rectangle((0, H - 8, W, H), fill=(255, 255, 255, 60))
    d.rectangle((0, H - 8, int(W * no / max(1, total)), H), fill=PURPLE)
    for k in range(1, total):
        xx = int(W * k / total)
        d.rectangle((xx - 1, H - 8, xx + 1, H), fill=(0, 0, 0, 160))
    if credit:
        f3 = font(22, False)
        c = str(credit)[:70]
        d.text((W - 56 - d.textlength(c, font=f3), H - 40), c, font=f3, fill=(255, 255, 255, 170))
    return im


def lower_third(title1, title2, en=""):
    layer = new_layer()
    d = ImageDraw.Draw(layer)
    f1, l1 = fit_lines(d, title1, 1000, 56, 36, 2)
    f2, l2 = fit_lines(d, title2, 1000, 56, 36, 2) if str(title2 or "").strip() else (None, [])
    h1 = sum(f1.getmetrics()[0] + f1.getmetrics()[1] + 6 for _ in l1)
    h2 = sum(f2.getmetrics()[0] + f2.getmetrics()[1] + 6 for _ in l2) if f2 else 0
    fe, le = (fit_lines(d, str(en).strip(), 1000, 30, 20, 1, bold=False) if str(en or "").strip() else (None, []))
    he = (fe.getmetrics()[0] + fe.getmetrics()[1] + 6) if le else 0
    wmax = max([d.textlength(x, font=f1) for x in l1] + ([d.textlength(x, font=f2) for x in l2] if f2 else [0]) + ([d.textlength(x, font=fe) for x in le] if le else [0]))
    h2 += he
    bh = h1 + h2 + 36
    y0 = H - 36 - CAP_IMG_H - 24 - bh
    rrect(layer, (60, y0, 60 + int(wmax) + 80, y0 + bh), 22, (10, 10, 16, 190))
    layer2 = ImageDraw.Draw(layer)
    layer2.rectangle((60, y0 + 14, 70, y0 + bh - 14), fill=PURPLE)
    y = y0 + 18
    for x in l1:
        layer2.text((96, y), x, font=f1, fill="white")
        y += f1.getmetrics()[0] + f1.getmetrics()[1] + 6
    for x in l2:
        layer2.text((96, y), x, font=f2, fill=YELLOW)
        y += f2.getmetrics()[0] + f2.getmetrics()[1] + 6
    for x in le:
        layer2.text((98, y), x, font=fe, fill=(235, 235, 245, 235))
        y += fe.getmetrics()[0] + fe.getmetrics()[1] + 6
    return layer


# ---------------------------------------------------------------- 자막
_DRAW = ImageDraw.Draw(Image.new("RGB", (4, 4)))


def _wrap(text, f, width):
    lines, cur = [], ""
    for w in str(text).split():
        t = w if not cur else cur + " " + w
        if cur and _DRAW.textlength(t, font=f) > width:
            lines.append(cur)
            cur = w
        else:
            cur = t
    if cur:
        lines.append(cur)
    return lines


def wide_cues(timings, dur):
    """[(시작, 끝, 텍스트)] 문장을 2줄에 들어가는 조각으로 나눠 글자 수 비율로 시간 배분"""
    f = font(54)
    cues = []
    for t in timings:
        st, en = float(t["start"]), float(t["end"])
        text = str(t["text"]).strip()
        if en <= st or not text:
            continue
        chunks, cur = [], ""
        for w in text.split():
            trial = (cur + " " + w).strip()
            if cur and len(_wrap(trial, f, CAP_W)) > 2:
                chunks.append(cur)
                cur = w
            else:
                cur = trial
        if cur:
            chunks.append(cur)
        wts = [max(1, len(re.sub(r"\s+", "", c))) for c in chunks]
        total, acc = float(sum(wts)), 0.0
        for c, wt in zip(chunks, wts):
            a = st + (en - st) * acc / total
            acc += wt
            b = st + (en - st) * acc / total
            cues.append([a, b, c])
    out = []
    for k, c in enumerate(cues):
        nxt = cues[k + 1][0] if k + 1 < len(cues) else dur
        end = nxt if nxt - c[1] < 0.6 else min(nxt, c[1] + 0.4)
        end = min(max(end, c[0] + 0.8), dur)
        if end > c[0]:
            out.append((c[0], end, c[2]))
    return out


def chunk_cues(timings, dur, max_chars=10, max_words=3):
    """[(시작, 끝, 텍스트)] 한 마디씩(2~3어절) 빠르게 넘기는 자막: 문장 시간을 글자 수 비율로 나눈다. 숫자·단위는 붙여서 끊지 않는다"""
    cues = []
    for t in timings:
        st, en = float(t["start"]), float(t["end"])
        text = str(t["text"]).strip()
        if en <= st or not text:
            continue
        chunks, cur = [], []
        for w in text.split():
            trial = cur + [w]
            if cur and (len(trial) > max_words or len(re.sub(r"\s+", "", "".join(trial))) > max_chars):
                chunks.append(" ".join(cur))
                cur = [w]
            else:
                cur = trial
        if cur:
            chunks.append(" ".join(cur))
        if len(chunks) > 1 and len(re.sub(r"\s+", "", chunks[-1])) <= 2:     # 한두 글자만 남은 꼬리는 앞 조각에 붙인다
            chunks[-2] += " " + chunks.pop()
        wts = [max(2, len(re.sub(r"\s+", "", c))) for c in chunks]
        total, acc = float(sum(wts)), 0.0
        for c, wt in zip(chunks, wts):
            cues.append([st + (en - st) * acc / total, st + (en - st) * (acc + wt) / total, c])
            acc += wt
    out = []
    for k, c in enumerate(cues):
        nxt = cues[k + 1][0] if k + 1 < len(cues) else dur
        end = nxt if nxt - c[1] < 0.5 else min(nxt, c[1] + 0.25)
        end = min(max(end, c[0] + 0.45), dur, nxt if nxt > c[0] + 0.3 else dur)
        out.append((c[0], end, c[2]))
    return out


def caption_img(text):
    f = font(54)
    lines = _wrap(text, f, CAP_W)[:2] or [""]
    asc, desc = f.getmetrics()
    lh = asc + desc + 8
    tw = max(_DRAW.textlength(x, font=f) for x in lines)
    pw, ph = int(min(W - 120, tw + 90)), int(lh * len(lines) + 34)
    im = Image.new("RGBA", (W, CAP_IMG_H), (0, 0, 0, 0))
    x0, y0 = (W - pw) // 2, CAP_IMG_H - ph - 4
    rrect(im, (x0, y0, x0 + pw, y0 + ph), 26, (8, 8, 14, 170))
    d = ImageDraw.Draw(im)
    y = y0 + 17
    for x in lines:
        d.text(((W - _DRAW.textlength(x, font=f)) / 2, y), x, font=f, fill="white", stroke_width=3, stroke_fill=(0, 0, 0))
        y += lh
    return arr(im)


# ---------------------------------------------------------------- 키워드 / 비교 카드
def keyword_img(text, en=""):
    layer = new_layer()
    d = ImageDraw.Draw(layer)
    f, lines = fit_lines(d, text, 560, 72, 40, 2)
    asc, desc = f.getmetrics()
    lh = asc + desc + 6
    en = str(en or "").strip()
    fe, el = (fit_lines(d, en, 560, 30, 20, 1, bold=False) if en else (None, []))
    eh = (fe.getmetrics()[0] + fe.getmetrics()[1] + 4) if en else 0
    wmax = max([d.textlength(x, font=f) for x in lines] + ([d.textlength(el[0], font=fe)] if en else []))
    bw, bh = int(wmax) + 90, lh * len(lines) + 36 + eh
    x0, y0 = W - 60 - bw, 150
    rrect(layer, (x0, y0, x0 + bw, y0 + bh), 24, (10, 10, 16, 120))
    d.rounded_rectangle((x0, y0, x0 + 16, y0 + bh), radius=8, fill=YELLOW)
    y = y0 + 18
    for x in lines:
        d.text((x0 + 52, y), x, font=f, fill=YELLOW, stroke_width=2, stroke_fill=(0, 0, 0))
        y += lh
    if en:
        d.text((x0 + 52, y), el[0], font=fe, fill=(240, 240, 248, 240), stroke_width=2, stroke_fill=(0, 0, 0))
    return layer, (x0, y0)


def term_img(term, desc, term_en="", desc_en=""):
    """전문 용어 설명 카드 (오른쪽 위, 키워드 카드 아래): 용어는 노란 글씨, 설명은 흰 글씨 2~3줄"""
    layer = new_layer()
    d = ImageDraw.Draw(layer)
    ft = font(54)
    fd, lines = fit_lines(d, desc, 700, 40, 30, 3, bold=False)
    asc, dsc = fd.getmetrics()
    lh = asc + dsc + 6
    en_txt = (str(term_en or "").strip() + (" - " + str(desc_en).strip() if str(desc_en or "").strip() else "")).strip(" -")
    fe, el = (fit_lines(d, en_txt, 700, 28, 20, 2, bold=False) if en_txt else (None, []))
    eh = ((fe.getmetrics()[0] + fe.getmetrics()[1] + 4) * len(el) + 10) if en_txt else 0
    wmax = max([d.textlength(term, font=ft)] + [d.textlength(x, font=fd) for x in lines] + [d.textlength(x, font=fe) for x in el])
    bw, bh = int(wmax) + 90, 54 + 26 + lh * len(lines) + 44 + eh
    x0, y0 = W - 60 - bw, 330
    rrect(layer, (x0, y0, x0 + bw, y0 + bh), 24, (10, 10, 16, 170))
    d.rounded_rectangle((x0, y0, x0 + 14, y0 + bh), radius=7, fill=PURPLE)
    d.text((x0 + 48, y0 + 22), term, font=ft, fill=YELLOW, stroke_width=2, stroke_fill=(0, 0, 0))
    y = y0 + 22 + 54 + 14
    for x in lines:
        d.text((x0 + 48, y), x, font=fd, fill="white", stroke_width=2, stroke_fill=(0, 0, 0))
        y += lh
    y += 8
    for x in el:
        d.text((x0 + 48, y), x, font=fe, fill=(225, 225, 235, 235), stroke_width=2, stroke_fill=(0, 0, 0))
        y += fe.getmetrics()[0] + fe.getmetrics()[1] + 4
    return layer


def compare_imgs(cmp_):
    """비교 카드 단계별 이미지 [행 0개 ... 행 N개] (줄이 하나씩 나타나게)"""
    rows = cmp_["rows"][:3]
    stages = []
    for k in range(len(rows) + 1):
        layer = Image.new("RGBA", (W, H), (6, 6, 12, 205))
        d = ImageDraw.Draw(layer)
        tf = font(60)
        text_c(d, W // 2, 96, cmp_.get("title") or f"{cmp_['left']} vs {cmp_['right']}", tf, "white", 3)
        colw, gap = 640, 40
        lx, rx = 120, W - 120 - colw
        hf = font(70)
        rrect(layer, (lx, 200, lx + colw, 300), 24, PURPLE + (255,))
        rrect(layer, (rx, 200, rx + colw, 300), 24, YELLOW + (255,))
        d.text((lx + colw // 2, 250), cmp_["left"][:16], font=hf, fill="white", anchor="mm")
        d.text((rx + colw // 2, 250), cmp_["right"][:16], font=hf, fill=(20, 20, 20), anchor="mm")
        d.text((W // 2, 250), "VS", font=font(56), fill=(255, 255, 255), anchor="mm")
        y = 330
        for i, r in enumerate(rows[:k]):
            for x0, who in ((lx, "left"), (rx, "right")):
                rrect(layer, (x0, y, x0 + colw, y + 150), 24, (255, 255, 255, 235))
                f, ls = fit_lines(d, r[who], colw - 60, 54, 32, 2)
                asc, desc = f.getmetrics()
                step = asc + desc + 4
                yy = y + 75 - step * len(ls) / 2 + step / 2
                for x in ls:
                    d.text((x0 + colw // 2, yy), x, font=f, fill=(20, 20, 28), anchor="mm")
                    yy += step
            lf, ll = fit_lines(d, r["label"], 360, 40, 26, 1)
            rrect(layer, (W // 2 - 190, y + 40, W // 2 + 190, y + 110), 20, (10, 10, 16, 255))
            d.text((W // 2, y + 75), ll[0], font=lf, fill="white", anchor="mm")
            y += 170
        stages.append(layer)
    return stages


# ---------------------------------------------------------------- 챕터 카드 / 인트로 / 요약
def blurred(img, dark=0.55):
    b = img.filter(ImageFilter.GaussianBlur(26))
    return Image.blend(b, Image.new("RGB", b.size, (8, 8, 14)), dark)


def chapter_card(no, total, head, sub_q, bg_img, out_path, seconds=3.0, en=""):
    """챕터 카드: 번호 + 소재 제목(한글(영어)) + 이 소재가 던지는 소주제 질문. (나라/장소 이름이 아니라 '무슨 이야기인지'가 먼저 보이게)"""
    from moviepy.editor import ImageClip
    im = blurred(bg_img).convert("RGBA")
    d = ImageDraw.Draw(im)
    cx = W // 2
    d.ellipse((cx - 100, 140, cx + 100, 340), fill=PURPLE)
    d.text((cx, 240), f"{no}", font=font(130), fill="white", anchor="mm")
    text_c(d, cx, 360, f"{no} / {total}", font(42, False), (235, 235, 245))
    f, ls = fit_lines(d, str(head), 1560, 110, 54, 2)
    y = 440
    for x in ls:
        text_c(d, cx, y, x, f, "white", 4)
        y += f.getmetrics()[0] + f.getmetrics()[1] + 6
    if str(en or "").strip():       # 한글 제목 밑 작은 영어
        ef, el = fit_lines(d, str(en).strip(), 1500, 44, 28, 1, bold=False)
        text_c(d, cx, y + 4, el[0], ef, (235, 235, 245), 3)
        y += ef.getmetrics()[0] + ef.getmetrics()[1] + 10
    if str(sub_q or "").strip():
        y += 24
        tf, tl = fit_lines(d, str(sub_q), 1500, 70, 40, 2)
        for x in tl:
            text_c(d, cx, y, x, tf, YELLOW, 3)
            y += tf.getmetrics()[0] + tf.getmetrics()[1] + 8
    gap = min(64, 1300 // max(1, total))
    x0 = cx - gap * (total - 1) / 2
    for k in range(total):
        r = 14 if k + 1 == no else 8
        d.ellipse((x0 + k * gap - r, 960 - r, x0 + k * gap + r, 960 + r), fill=PURPLE if k + 1 <= no else (255, 255, 255, 110))
    clip = ImageClip(arr(im.convert("RGB"))).set_duration(seconds).fadein(0.3).fadeout(0.25)
    write_clip(clip.set_audio(silent(seconds)), out_path)
    close_all(clip)
    return seconds


_ORD_START = re.compile(r"^\s*(하나|둘|셋|넷|다섯|여섯|일곱|여덟|아홉|열|열하나|열둘|첫|두|세|네|[0-9]+)\s*(번째)?\s*[,.:]")


def _agenda_marks(text, n, dur, timing_path=None, sent_map=None):
    """소개 멘트에서 목차 항목('하나, …' 문장)의 [시작, 끝) 시각. 음성 타이밍 파일이 있으면 실제 문장 시간, 없으면 글자 수 비례.
    -> [(start, end)] * n"""
    import build_video as B
    sents = [x.strip() for x in re.split(r"(?<=[.!?。！？])\s+", str(text or "").strip()) if x.strip()]
    lens = [max(1, len(re.sub(r"\s", "", x))) for x in sents]
    tot = float(sum(lens)) or 1.0
    cum = [0]
    for L_ in lens:
        cum.append(cum[-1] + L_)
    timings = None
    if timing_path and Path(str(timing_path)).exists():
        try:
            timings = B.load_timings(Path(str(timing_path)), dur, " ".join(sents))
        except Exception:
            timings = None

    def at(k):      # k번째 문장 시작 시각 (k == len(sents) 이면 끝)
        if k >= len(sents):
            return dur
        fr = cum[k] / tot
        return B.time_at_fraction(fr, timings) if timings else fr * dur

    if sent_map and len(sent_map) == n and max(sent_map) < len(sents):       # 번호 없이 흐르는 멘트: 소재별로 해당 문장이 시작되는 시각에 맞춰 전환
        out = []
        for j, i in enumerate(sent_map):
            end = at(sent_map[j + 1]) if j + 1 < n else at(i + 1)
            out.append((max(0.3, at(i) - 0.05), max(end, at(i) + 1.0)))
        return out
    hits = [i for i, x in enumerate(sents) if _ORD_START.match(x)]
    if len(hits) == n:
        out = []
        for j, i in enumerate(hits):
            end = at(hits[j + 1]) if j + 1 < n else at(i + 1)
            out.append((max(0.3, at(i) - 0.05), max(end, at(i) + 1.0)))
        return out
    a, b = dur * 0.30, dur * 0.88
    step = (b - a) / max(1, n)
    return [(a + step * i, a + step * (i + 1)) for i in range(n)]


def intro_agenda(title_lines, agenda, text, audio_path, channel, handle, av_path, out_path, timing_path=None, lead_img=None, sent_map=None, hook=None):
    """목차형 인트로: 위쪽에 점이 순서대로 이어지고, 멘트가 소개하는 소재만 밝고 크게(대표 이미지+짧은 이름) 나온다.
    지난 소재는 작고 흐리게, 다음 소재는 작은 점으로만 보인다. 소개 시각은 실제 음성 문장 시간 기준.
    agenda = [{'label': 이름, 'img': PIL.Image}]"""
    import build_video as B
    from moviepy.editor import AudioFileClip, CompositeVideoClip, ImageClip
    audio = AudioFileClip(exact_audio(audio_path)) if audio_path and Path(audio_path).exists() else None
    n = len(agenda)
    adur = audio.duration if audio else 0
    dur = max(8.0, adur + 0.6)
    marks = _agenda_marks(text, n, adur or dur, timing_path, sent_map)
    bg = motion_clip([agenda[0]["img"]], dur, starts=[0], zoom=0.06, xfade=0.3)
    shade = np.zeros((H, W, 4), np.uint8)
    shade[..., 3] = 175
    clips = [ImageClip(arr(Image.fromarray(shade, "RGBA"))).set_duration(dur)]

    head = new_layer()
    d = ImageDraw.Draw(head)
    brand_l = new_layer()      # 채널 아바타·이름: 처음 몇 초만 보이고 사라진다
    if BRAND.get("intro_logo", True):
        av = avatar(av_path, 64, channel)
        brand_l.paste(av, (60, 44), av)
    if BRAND.get("intro_name", True) and channel:
        ImageDraw.Draw(brand_l).text((140, 56), str(channel), font=font(34), fill="white", stroke_width=2, stroke_fill=(0, 0, 0))
    y = 130
    for j, t in enumerate(title_lines):
        f, ls = fit_lines(d, t, W - 260, 60, 40, 2)
        for x in ls:
            text_c(d, W // 2, y, x, f, "white" if j == 0 else YELLOW, 5)
            y += f.getmetrics()[0] + f.getmetrics()[1] + 4
    clips.append(ImageClip(arr(head)).set_duration(dur).crossfadein(0.3))
    clips.append(ImageClip(arr(brand_l)).set_duration(min(3.6, dur)).crossfadein(0.3).crossfadeout(0.6))

    dot_y = max(y + 70, 270)
    gap = min(190, int(1500 / max(1, n - 1))) if n > 1 else 0
    x0 = W // 2 - gap * (n - 1) / 2

    def state(k, dyn=False):        # k: 활성 소재 번호(0~n-1), -1 = 소개 전, n = 소개 끝 / dyn=True 면 사진·테두리는 빼고(따로 움직임)
        lay = new_layer()
        dd = ImageDraw.Draw(lay)
        if n > 1:
            dd.line((x0, dot_y, x0 + gap * (n - 1), dot_y), fill=(255, 255, 255, 70), width=5)
            if k > 0:
                dd.line((x0, dot_y, x0 + gap * min(k, n - 1), dot_y), fill=PURPLE + (255,), width=7)
        for i in range(n):
            cx = x0 + gap * i
            if i == k:
                r = 44
                dd.ellipse((cx - r - 7, dot_y - r - 7, cx + r + 7, dot_y + r + 7), outline=YELLOW, width=5)
                dd.ellipse((cx - r, dot_y - r, cx + r, dot_y + r), fill=PURPLE + (255,))
                dd.text((cx, dot_y), str(i + 1), font=font(50), fill="white", anchor="mm")
            elif i < k or k >= n:       # 이미 소개한 소재: 작고 흐리게
                r = 24
                dd.ellipse((cx - r, dot_y - r, cx + r, dot_y + r), fill=(120, 120, 130, 150))
                dd.text((cx, dot_y), str(i + 1), font=font(26), fill=(235, 235, 240, 170), anchor="mm")
            else:                        # 아직 안 나온 소재: 작은 빈 점
                r = 20
                dd.ellipse((cx - r, dot_y - r, cx + r, dot_y + r), outline=(255, 255, 255, 110), width=3)
        if k == -1 and hook:            # 첫 문장 동안: 이번 영상의 핵심 한 줄을 크게
            hy = dot_y + 120
            for j_, t_ in enumerate(hook):
                hf_ = font(118 if j_ else 92)
                text_c(dd, W // 2, hy, t_, hf_, YELLOW if j_ == 0 else "white", 9)
                hy += 150
        if 0 <= k < n:
            a = agenda[k]
            cw, ch = 800, 450
            cx0, cy0 = (W - cw) // 2, dot_y + 80
            if not dyn:
                im = a["img"].convert("RGB")
                sc = max(cw / im.width, ch / im.height)
                im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))))
                l, t = (im.width - cw) // 2, (im.height - ch) // 2
                thumb = im.crop((l, t, l + cw, t + ch)).convert("RGBA")
                m = Image.new("L", (cw, ch), 0)
                ImageDraw.Draw(m).rounded_rectangle((0, 0, cw - 1, ch - 1), 30, fill=255)
                lay.paste(thumb, (cx0, cy0), m)
                dd.rounded_rectangle((cx0, cy0, cx0 + cw, cy0 + ch), 30, outline=YELLOW, width=6)
            f2, ls = fit_lines(dd, str(a["label"]), W - 200, 62, 34, 1)
            asc, desc = f2.getmetrics()
            yy = cy0 + ch + 22
            for x in ls:
                text_c(dd, W // 2, yy, x, f2, "white", 4)
                yy += asc + desc
        return lay

    edges = [0.3] + [m[0] for m in marks] + [marks[-1][1], dur]
    # 소개 전(제목만 + 점)
    clips.append(ImageClip(arr(state(-1))).set_start(0.3).set_duration(max(0.3, marks[0][0] - 0.3 + 0.15)).crossfadein(0.25))
    from moviepy.editor import VideoClip
    cw_, ch_ = 800, 450
    mask_arr = np.zeros((ch_, cw_), np.float32)
    _m = Image.new("L", (cw_, ch_), 0)
    ImageDraw.Draw(_m).rounded_rectangle((0, 0, cw_ - 1, ch_ - 1), 30, fill=255)
    mask_arr = np.asarray(_m, np.float32) / 255.0
    border_lay = new_layer()
    ImageDraw.Draw(border_lay).rounded_rectangle(((W - cw_) // 2, dot_y + 80, (W - cw_) // 2 + cw_, dot_y + 80 + ch_), 30, outline=YELLOW, width=6)
    for i, (s_, e_) in enumerate(marks):
        nxt = marks[i + 1][0] if i + 1 < n else e_
        sd_ = max(0.5, min(dur, nxt) - s_ + 0.1)
        clips.append(ImageClip(arr(state(i, dyn=True))).set_start(s_).set_duration(sd_).crossfadein(0.18))
        big_ = agenda[i]["img"].convert("RGB")
        sc_ = max(cw_ * 1.2 / big_.width, ch_ * 1.2 / big_.height)
        big_ = big_.resize((max(1, int(big_.width * sc_)), max(1, int(big_.height * sc_))))
        sign_ = 1 if i % 2 == 0 else -1                     # 소재마다 확대 / 이동 방향을 바꿔 계속 움직이게

        def _tf(t, big_=big_, sd_=sd_, sign_=sign_):
            p_ = min(max(t / max(sd_, 0.1), 0.0), 1.0)
            z = 1.0 + 0.16 * p_
            ww, hh = cw_ * 1.2 / z, ch_ * 1.2 / z
            cx_ = big_.width / 2 + sign_ * (p_ - 0.5) * (big_.width - ww) * 0.8
            cy_ = big_.height / 2
            box = (cx_ - ww / 2, cy_ - hh / 2, cx_ + ww / 2, cy_ + hh / 2)
            return np.asarray(big_.crop(tuple(int(v) for v in box)).resize((cw_, ch_), Image.BILINEAR))

        tc_ = VideoClip(_tf, duration=sd_).set_mask(VideoClip(lambda t: mask_arr, ismask=True, duration=sd_)).set_start(s_).set_position(((W - cw_) // 2, dot_y + 80)).crossfadein(0.18)
        clips.append(tc_)
        clips.append(ImageClip(arr(border_lay)).set_start(s_).set_duration(sd_).crossfadein(0.18))
    if lead_img is not None:        # 첫 장면: 완성 썸네일을 화면 가득 보여 주며 후크 멘트 (이후 항목별 이미지로 전환)
        try:
            li_ = lead_img.convert("RGB")
            sc_l = max(W * 1.12 / li_.width, H * 1.12 / li_.height)
            li_ = li_.resize((max(1, int(li_.width * sc_l)), max(1, int(li_.height * sc_l))))
            ld_ = max(1.5, marks[0][0] + 0.2)

            def _lf(t, li_=li_, ld_=ld_):
                p_ = min(max(t / ld_, 0.0), 1.0)
                z = 1.12 + 0.10 * p_
                ww, hh = li_.width * 1.0 / z * 1.0, li_.height * 1.0 / z * 1.0
                cx_, cy_ = li_.width / 2, li_.height / 2
                box = (cx_ - ww / 2, cy_ - hh / 2, cx_ + ww / 2, cy_ + hh / 2)
                return np.asarray(li_.crop(tuple(int(v) for v in box)).resize((W, H), Image.BILINEAR))

            clips.append(VideoClip(_lf, duration=ld_).set_start(0).crossfadeout(0.25))
        except Exception as e_:
            print(f"  인트로 썸네일 장면 실패: {type(e_).__name__}: {e_}", flush=True)
    if timing_path and Path(str(timing_path)).exists() and os.environ.get("LF_CAP", "chunk") == "chunk":     # 인트로 자막도 한 마디씩 (소리 없이도 읽히게)
        try:
            for a_, b_, t_ in chunk_cues(B.load_timings(Path(str(timing_path)), adur or dur, text), adur or dur):
                clips.append(ImageClip(caption_img(t_)).set_start(a_).set_duration(max(0.3, b_ - a_)).set_position((0, H - 36 - CAP_IMG_H)))
        except Exception as e_:
            print(f"  인트로 자막 실패: {type(e_).__name__}: {e_}", flush=True)
    clips.append(ImageClip(arr(state(n))).set_start(marks[-1][1]).set_duration(max(0.3, dur - marks[-1][1])).crossfadein(0.25))
    final = CompositeVideoClip([bg] + clips, size=(W, H)).set_duration(dur).fadeout(0.3)
    final = final.set_audio(padded_audio(audio, dur, 0.3) if audio else silent(dur))
    write_clip(final, out_path)
    close_all(final, audio) if audio else close_all(final)
    return dur


def intro(title_lines, n, imgs, audio_path, channel, handle, av_path, out_path, slow=False, badge=None):
    from moviepy.editor import AudioFileClip, CompositeVideoClip, ImageClip
    audio = AudioFileClip(exact_audio(audio_path)) if audio_path and Path(audio_path).exists() else None
    dur = max(10.0, (audio.duration if audio else 0) + (2.5 if slow else 1.5))
    k = max(1, min(len(imgs), int(dur // (5.5 if slow else 1.4))))
    cut = dur / k
    srcs = [imgs[i % len(imgs)] for i in range(k)]
    bg = motion_clip(srcs, dur, starts=[i * cut for i in range(k)], zoom=(0.07 if slow else 0.14), xfade=(0.9 if slow else 0.35))
    shade = np.zeros((H, W, 4), np.uint8)
    shade[..., 3] = 150
    layer = Image.fromarray(shade, "RGBA")
    d = ImageDraw.Draw(layer)
    if BRAND.get("intro_logo", True):
        av = avatar(av_path, 110, channel)
        layer.paste(av, (W // 2 - 55, 90), av)
    if BRAND.get("intro_name", True) and channel:
        text_c(d, W // 2, 218, channel, font(42), "white", 2)
    y = 380
    for j, t in enumerate(title_lines):
        f, ls = fit_lines(d, t, W - 300, 120, 62, 2)
        for x in ls:
            text_c(d, W // 2, y, x, f, "white" if j == 0 else YELLOW, 5)
            y += f.getmetrics()[0] + f.getmetrics()[1] + 10
    rrect(layer, (W // 2 - 190, y + 40, W // 2 + 190, y + 130), 40, PURPLE + (255,))
    text_c(d, W // 2, y + 56, (badge or L["stories"](n)), font(52), "white")
    title_clip = ImageClip(arr(layer)).set_duration(dur - 0.6).set_start(0.6).crossfadein(0.5)
    final = CompositeVideoClip([bg, title_clip], size=(W, H)).set_duration(dur)
    final = final.set_audio(padded_audio(audio, dur, 0.5) if audio else silent(dur))
    write_clip(final, out_path)
    close_all(final, audio) if audio else close_all(final)
    return dur


def recap_screen(items, bg_img, audio_path, channel, handle, av_path, out_path, cards=True, text=None, timing_path=None, key_phrase=None):
    """items = [(번호, 소재 제목, 한 줄 요약)]
    카드는 멘트가 그 소재를 말할 때 하나씩 나온다: 지금 말하는 소재는 밝고 크게(살짝 튀어나옴), 이미 말한 소재는 흐리게.
    마지막 견해/질문 멘트가 나오면 카드를 모두 치우고 핵심 문구(key_phrase)만 보여 준다."""
    from moviepy.editor import AudioFileClip, CompositeVideoClip, ImageClip
    audio = AudioFileClip(exact_audio(audio_path)) if audio_path and Path(audio_path).exists() else None
    n = len(items)
    A_ = audio.duration if audio else 0.0
    dur = max(10.0, A_ + 3.0)
    bg = ImageClip(arr(blurred(bg_img, 0.62))).set_duration(dur)
    marks = _agenda_marks(text, n, A_ or dur, timing_path) if (cards and text) else None
    if cards and not marks:
        step = max(1.6, min(3.5, (dur - 4.0) / max(1, n)))
        marks = [(0.8 + i * step, 0.8 + (i + 1) * step) for i in range(n)]
    clips = []
    if not cards:
        head = new_layer()
        text_c(ImageDraw.Draw(head), W // 2, H // 2 - 70, str(channel or ""), font(96), "white", 3)
        if handle:
            text_c(ImageDraw.Draw(head), W // 2, H // 2 + 50, str(handle), font(52), "white", 2)
        clips.append(ImageClip(arr(head)).set_duration(dur).crossfadein(0.4))
    else:
        colw = 1500
        lh = min(124, 800 // max(1, n))
        top_ = 190

        def state(k):         # k = 지금 말하는 소재(0~n-1)
            lay = new_layer()
            dh = ImageDraw.Draw(lay)
            text_c(dh, W // 2, 60, L["recap"], font(76), "white", 3)
            for i in range(k + 1):
                x0, y0 = (W - colw) // 2, top_ + i * lh
                cur = i == k
                pad = 14 if cur else 0
                box = (x0 - pad, y0 - pad // 2, x0 + colw + pad, y0 + lh - 14 + pad // 2)
                a_bg, a_tx = (235, 255) if cur else (110, 120)
                rrect(lay, box, 24, (10, 10, 18, a_bg))
                if cur:
                    dh.rounded_rectangle(box, 24, outline=YELLOW, width=5)
                no, head_, line = items[i]
                cy = (box[1] + box[3]) // 2
                dh.ellipse((x0 + 14, cy - 32, x0 + 78, cy + 32), fill=(PURPLE + (255,)) if cur else (110, 110, 125, 200))
                dh.text((x0 + 46, cy), str(no), font=font(44), fill=(255, 255, 255, a_tx), anchor="mm")
                f, ls = fit_lines(dh, f"{head_}  ·  {line}", colw - 130, 46 if cur else 38, 26, 2, bold=cur)
                asc, desc = f.getmetrics()
                yy = cy - (asc + desc) * len(ls) / 2
                for x in ls:
                    dh.text((x0 + 100, yy), x, font=f, fill=(255, 255, 255, a_tx))
                    yy += asc + desc
            return lay

        for i, (s_, e_) in enumerate(marks):
            nxt = marks[i + 1][0] if i + 1 < n else e_
            clips.append(ImageClip(arr(state(i))).set_start(s_).set_duration(max(0.5, nxt - s_ + 0.05)).crossfadein(0.25))
        # 견해/질문 멘트: 카드를 치우고 핵심 문구
        t_end = marks[-1][1]
        kp = str(key_phrase or "").strip()
        if kp:
            lay = new_layer()
            dk = ImageDraw.Draw(lay)
            f, ls = fit_lines(dk, kp, W - 360, 104, 58, 3)
            asc, desc = f.getmetrics()
            hh = (asc + desc + 12) * len(ls)
            y = (H - hh) // 2 - 20
            rrect(lay, (150, y - 50, W - 150, y + hh + 50), 40, (10, 10, 18, 150))
            for x in ls:
                text_c(dk, W // 2, y, x, f, YELLOW, 5)
                y += asc + desc + 12
            if channel:
                text_c(dk, W // 2, H - 170, str(channel) + (f"  {handle}" if handle else ""), font(44), (255, 255, 255, 230), 2)
            clips.append(ImageClip(arr(lay)).set_start(t_end).set_duration(max(1.0, dur - t_end)).crossfadein(0.4))
    cta = str(BRAND.get("cta") or "").strip()
    if cta:
        end = new_layer()
        de = ImageDraw.Draw(end)
        rrect(end, (W // 2 - 420, 900, W // 2 + 420, 1010), 50, PURPLE + (255,))
        text_c(de, W // 2, 918, cta, font(46), "white")
        clips.append(ImageClip(arr(end)).set_start(max(0.5, dur - 4.5)).set_duration(4.5).crossfadein(0.4))
    final = CompositeVideoClip([bg] + clips, size=(W, H)).set_duration(dur).fadeout(0.5)
    final = final.set_audio(padded_audio(audio, dur, 0.4) if audio else silent(dur))
    write_clip(final, out_path)
    close_all(final, audio) if audio else close_all(final)
    return dur


def recap_snapshot(items, pics, audio_path, channel, handle, out_path, key_phrase=None, text=None, timing_path=None):
    """요약을 PPT식 목록 대신 '스냅샷'으로: 장면마다 핵심 사진(천천히 움직임) + 큰 핵심 문구가 차례로 지나가고,
    지나간 장면은 아래에 작은 사진 띠로 쌓인다. 마지막에 핵심 문장."""
    from moviepy.editor import AudioFileClip, CompositeVideoClip, ImageClip, VideoClip
    audio = AudioFileClip(exact_audio(audio_path)) if audio_path and Path(audio_path).exists() else None
    n = len(items)
    A_ = audio.duration if audio else 0.0
    dur = max(10.0, A_ + 2.5)
    bgsrc = pics[0].convert("RGB").resize((W, H))
    bg = ImageClip(arr(blurred(bgsrc, 0.72))).set_duration(dur)
    span0, span1 = 0.6, max(0.6 + 2.0 * n, (A_ or dur) * (0.72 if key_phrase else 0.95))
    step = (span1 - span0) / n
    marks = [(span0 + i * step, span0 + (i + 1) * step) for i in range(n)]
    PW, PH = 760, 640                  # 사진 크기
    px, py = 150, 150
    tw_ = int(min(200, (W - 300) / max(1, n) - 14))
    th = tw_ * 3 // 4
    strip_y = H - th - 60
    clips = []
    for i, (a, b) in enumerate(marks):
        b2 = marks[i + 1][0] + 0.3 if i + 1 < n else (span1 + 0.3)
        d_ = max(1.0, b2 - a)
        no, head_, line = items[i]
        lay = new_layer()
        dh = ImageDraw.Draw(lay)
        rrect(lay, (px - 16, py - 16, px + PW + 16, py + PH + 16), 14, (255, 255, 255, 245))        # 스냅샷 테두리
        # 오른쪽: 번호 + 핵심어 + 한 줄
        tx = px + PW + 90
        tw = W - tx - 120
        dh.ellipse((tx, py + 10, tx + 90, py + 100), fill=PURPLE + (255,))
        dh.text((tx + 45, py + 55), str(no), font=font(56), fill="white", anchor="mm")
        f1, l1 = fit_lines(dh, str(head_), tw, 92, 52, 2)
        a1, d1 = f1.getmetrics()
        y = py + 130
        for x in l1:
            dh.text((tx, y), x, font=f1, fill=YELLOW, stroke_width=4, stroke_fill=(0, 0, 0))
            y += a1 + d1 + 4
        f2, l2 = fit_lines(dh, str(line), tw, 50, 34, 3, bold=False)
        a2, d2 = f2.getmetrics()
        y += 24
        for x in l2:
            dh.text((tx, y), x, font=f2, fill=(255, 255, 255, 245), stroke_width=2, stroke_fill=(0, 0, 0))
            y += a2 + d2 + 4
        # 지나간 장면 띠
        for j in range(i):
            tx0 = 150 + j * (tw_ + 14)
            rrect(lay, (tx0 - 5, strip_y - 5, tx0 + tw_ + 5, strip_y + th + 5), 8, (255, 255, 255, 200))
            th_im = pics[j % len(pics)].convert("RGB").resize((tw_, th))
            lay.paste(th_im.convert("RGBA"), (tx0, strip_y))
        clips.append(ImageClip(arr(lay)).set_start(a).set_duration(d_).crossfadein(0.35))
        src = pics[i % len(pics)].convert("RGB")
        base = src.resize((int(PW * 1.2), int(PH * 1.2)))
        def mk(t, base=base, d_=d_):
            z = 1.0 + 0.12 * min(1.0, t / max(1.0, d_))
            cw, ch = PW / (1.2 * z), PH / (1.2 * z)
            cx, cy = base.width / 2, base.height / 2
            box = (cx - cw * 1.2 / 2 * 1.0, cy - ch * 1.2 / 2 * 1.0, cx + cw * 1.2 / 2, cy + ch * 1.2 / 2)
            return np.asarray(base.crop(tuple(int(v) for v in box)).resize((PW, PH)))
        pv = VideoClip(mk, duration=d_).set_start(a).set_position((px, py)).crossfadein(0.35)
        clips.append(pv)
    kp = str(key_phrase or "").strip()
    if kp:
        t_end = span1 + 0.3
        lay = new_layer()
        dk = ImageDraw.Draw(lay)
        f, ls = fit_lines(dk, kp, W - 360, 104, 58, 3)
        asc, desc = f.getmetrics()
        hh = (asc + desc + 12) * len(ls)
        y = (H - hh) // 2 - 20
        rrect(lay, (150, y - 50, W - 150, y + hh + 50), 40, (10, 10, 18, 190))
        for x in ls:
            text_c(dk, W // 2, y, x, f, YELLOW, 5)
            y += asc + desc + 12
        clips.append(ImageClip(arr(lay)).set_start(t_end).set_duration(max(1.0, dur - t_end)).crossfadein(0.4))
    cta = str(BRAND.get("cta") or "").strip()
    if cta:
        end = new_layer()
        de = ImageDraw.Draw(end)
        rrect(end, (W // 2 - 420, 900, W // 2 + 420, 1010), 50, PURPLE + (255,))
        text_c(de, W // 2, 918, cta, font(46), "white")
        clips.append(ImageClip(arr(end)).set_start(max(span1 + 0.3, dur - 4.5)).set_duration(min(4.5, dur - span1 - 0.3)).crossfadein(0.4))
    final = CompositeVideoClip([bg] + clips, size=(W, H)).set_duration(dur).fadeout(0.5)
    final = final.set_audio(padded_audio(audio, dur, 0.4) if audio else silent(dur))
    write_clip(final, out_path)
    close_all(final, audio) if audio else close_all(final)
    return dur


# ---------------------------------------------------------------- 빠른 합성 (본편)
class Ov:
    """시간 구간 동안 프레임 위에 얹는 작은 RGBA 조각 (투명 부분은 잘라내 계산량을 줄임)"""
    def __init__(self, layer, s, e, x=0, y=0, fi=0.0, fo=0.0, slide=0):
        if not isinstance(layer, Image.Image):
            layer = Image.fromarray(layer, "RGBA")
        bb = layer.getchannel("A").getbbox()
        if bb is None:
            bb = (0, 0, 1, 1)
        crop = np.asarray(layer.crop(bb), dtype=np.float32)
        self.rgb, self.a = crop[..., :3], crop[..., 3:4] / 255.0
        self.x, self.y = x + bb[0], y + bb[1]
        self.h, self.w = crop.shape[:2]
        self.s, self.e, self.fi, self.fo, self.slide = s, e, fi, fo, slide

    def apply(self, frame, t):
        if not (self.s <= t < self.e):
            return
        k = 1.0
        if self.fi and t - self.s < self.fi:
            k = (t - self.s) / self.fi
        if self.fo and self.e - t < self.fo:
            k = min(k, (self.e - t) / self.fo)
        dx = int((1 - min((t - self.s) / 0.3, 1.0)) ** 2 * self.slide) if self.slide else 0
        x0, y0 = self.x + dx, self.y
        xa, xb = max(0, x0), min(W, x0 + self.w)
        ya, yb = max(0, y0), min(H, y0 + self.h)
        if xb <= xa or yb <= ya:
            return
        rgb = self.rgb[ya - y0:yb - y0, xa - x0:xb - x0]
        a = self.a[ya - y0:yb - y0, xa - x0:xb - x0] * k
        reg = frame[ya:yb, xa:xb].astype(np.float32)
        frame[ya:yb, xa:xb] = (reg * (1 - a) + rgb * a).astype(np.uint8)


_ANIM_BG = None


def _anim_canvas(spec, lt, d, fr):
    """애니메이션 그래픽을 16:9 화면 가운데(880x880)에 올린다. 앞뒤 0.35초는 원래 화면과 섞는다."""
    global _ANIM_BG
    import anim_info as AI
    if _ANIM_BG is None:
        yy, xx = np.mgrid[0:H, 0:W]
        v = 1 - 0.35 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
        _ANIM_BG = np.stack([10 * v, 14 * v, 28 * v], -1).clip(0, 255).astype(np.uint8)
    p = min(lt / max(d * 0.82, 0.01), 1.0)
    g = np.asarray(AI.frame(spec, p).resize((880, 880), Image.BILINEAR).convert("RGB")).astype(np.float32)
    # 뒤 장면 사진은 어둡게 + 흐리게(축소 후 확대)로 깔고, 그래픽의 배경색 픽셀은 반투명으로 비워 사진이 비치게 한다
    small = fr[::8, ::8].astype(np.float32)
    back = np.asarray(Image.fromarray(small.astype(np.uint8)).resize((W, H), Image.BILINEAR)).astype(np.float32) * 0.62
    x0 = (W - 880) // 2
    cv = back.copy()
    sharp = fr[30:910, x0:x0 + 880].astype(np.float32) * 0.55     # 가운데 패널 뒤는 선명한 사진 (조금 더 어둡게)
    al = np.full((880, 880, 1), 1.0, np.float32)
    for col, aa in (((12, 16, 30), 0.42), ((10, 16, 32), 0.42), ((58, 74, 112), 0.78), ((34, 44, 76), 0.7), ((48, 58, 92), 0.8)):
        m = (np.abs(g - np.array(col, np.float32)).max(axis=2) <= 3)[..., None]
        al = np.where(m, aa, al)
    cv[30:910, x0:x0 + 880] = sharp * (1 - al) + g * al
    a = min(1.0, lt / 0.35, max(0.0, (d - lt) / 0.35))
    return ((fr.astype(np.float32) * (1 - a) + cv * a)).astype(np.uint8) if a < 1.0 else cv.astype(np.uint8)


def segment(idx, item, rec, no, total, out_path, channel, handle, av_path, burn=True):
    """rec: dict(narration, audio, timing, keywords, compare). -> (길이, 자막 조각 목록, 첫 사진)"""
    import build_video as B
    from moviepy.editor import AudioFileClip, VideoClip
    country = B.safe_country(item)
    narr, ap, tp = rec["narration"], Path(rec["audio"]), (Path(rec["timing"]) if rec.get("timing") else None)
    audio = AudioFileClip(exact_audio(ap))
    dur = float(audio.duration)
    paths = B.get_visual_paths(idx, item)
    srcs, real = load_sources(paths, country)
    timings = B.load_timings(tp, dur, narr)
    starts = B.scene_starts(narr, timings, dur, len(srcs), n_img=B.lead_images(paths), sent_map=item.get("scene_map"), img_map=item.get("scene_img"))
    srcs = B.apply_scene_order(srcs, item, narr)
    print(f"  [{no}/{total}] {idx} {country}: {dur:.1f}초, 이미지 {real}/{len(srcs)}장, 키워드 {len(rec.get('keywords') or [])}, 비교 {'O' if rec.get('compare') else 'X'}", flush=True)
    t1, t2 = B.split_title(item)
    if str(rec.get("title1") or "").strip() or str(rec.get("title2") or "").strip():
        t1, t2 = str(rec.get("title1") or "").strip(), str(rec.get("title2") or "").strip()
    credit = (B.credit_label(item) if real else "") or ""

    sents = [x for x in re.split(r"(?<=[.!?。！？])\s+|\n+", narr.strip()) if x.strip()]
    total_chars = sum(len(re.sub(r"\s+", "", x)) for x in sents) or 1
    cum = [0]
    for x in sents:
        cum.append(cum[-1] + len(re.sub(r"\s+", "", x)))

    def sent_time(n_):
        return 0.0 if n_ <= 1 else B.time_at_fraction(cum[n_ - 1] / total_chars, timings)

    def needle_time(n_, needle=""):
        """n_번째 문장 안에서 needle(핵심 단어)이 말해지는 시각 (글자 수 비례). 못 찾으면 문장 시작"""
        n_ = max(1, min(int(n_), len(sents)))
        nd = re.sub(r"\s+", "", str(needle or ""))
        pos = re.sub(r"\s+", "", sents[n_ - 1]).find(nd) if nd else -1
        if pos < 0:
            return sent_time(n_)
        return B.time_at_fraction(min(0.999, (cum[n_ - 1] + pos) / total_chars), timings)

    if real < len(srcs):
        MISSING.append((idx, country, real, len(srcs)))
    clips = [c for c in (rec.get("clips") or []) if c.get("path") and Path(c["path"]).exists() and c.get("use", True) is not False]
    entries = [("img", srcs[i], i) for i in range(len(srcs))]
    starts_bg = list(starts[:len(srcs)])
    cues_img = [c for c in (rec.get("images") or []) if isinstance(c, dict)]
    if cues_img:      # 사람이 지정한 '이 문장부터 이 사진/영상' 큐
        seq = []
        for c in sorted(cues_img, key=lambda c: int(c.get("sentence", 1) or 1)):
            try:
                s_ = int(c.get("sentence", 1))
            except (TypeError, ValueError):
                continue
            if not 1 <= s_ <= len(sents):
                continue
            if c.get("clip"):
                k_ = int(c["clip"])
                if 1 <= k_ <= len(rec.get("clips") or []) and (rec["clips"][k_ - 1] or {}).get("path") and Path(rec["clips"][k_ - 1]["path"]).exists() \
                        and (rec["clips"][k_ - 1] or {}).get("use", True) is not False:
                    seq.append((sent_time(s_), ("vid", rec["clips"][k_ - 1]["path"])))
            elif c.get("scene"):
                k_ = int(c["scene"])
                if 1 <= k_ <= len(srcs):
                    seq.append((sent_time(s_), ("img", srcs[k_ - 1], k_ - 1)))
        if seq:
            if seq[0][0] > 0.05:
                seq.insert(0, (0.0, ("img", srcs[0], 0)))
            seq[0] = (0.0, seq[0][1])
            for i in range(1, len(seq)):
                seq[i] = (max(seq[i][0], seq[i - 1][0] + 1.6), seq[i][1])
            seq = [x for x in seq if x[0] < dur - 1.0] or seq[:1]
            starts_bg, entries = [t for t, _ in seq], [e for _, e in seq]
    elif clips:       # 스톡 영상: 자동 배치 (사진 장면 몇 개를 영상으로 바꿈)
        n_img = len(entries)
        for j, c in enumerate(clips[:3]):
            pos = min(n_img - 1, max(1, round((j + 1) * n_img / (min(len(clips), 3) + 1))))
            entries[pos] = ("vid", c["path"])
    _stx = scene_texts_for(starts_bg, dur, sents, sent_time)
    if any(e[0] == "vid" for e in entries):
        bg = hybrid_bg(entries, dur, starts_bg, zoom=0.15, scene_texts=_stx)
    else:
        bg = motion_clip([e[1] for e in entries], dur, starts=starts_bg, zoom=0.15, scene_texts=_stx)

    # 항상 보이는 표시(위/아래 그라데이션 포함)는 위·아래 띠 영역만 계산한다
    _en_ = str(rec.get("title_en") or item.get("title_en") or "")
    hud = np.asarray(make_hud(no, total, str(rec.get("head") or (t1 + " " + t2).strip()), channel, handle, av_path, credit, en=_en_, part="base"), dtype=np.float32)
    bands = [(0, 250), (H - 450, H)]
    hud_rgb = [hud[a:b, :, :3] for a, b in bands]
    hud_a = [hud[a:b, :, 3:4] / 255.0 for a, b in bands]

    ovs = [Ov(lower_third(t1, t2, _en_), 0.6, 0.6 + min(6.0, max(2.0, dur - 1)), fi=0.4, fo=0.4)]
    if no == 1 and BRAND.get("hud", True) and os.environ.get("LF_PILL", "0") == "1":       # 채널 표시(인트로에서 처음에만 보여주므로 기본은 끔)
        ovs.append(Ov(make_hud(no, total, "", channel, handle, av_path, "", part="pill"), 0.0, min(7.0, max(2.0, dur - 1)), fi=0.3, fo=0.6))
    cmp_win = None
    cmp_ = rec.get("compare") if (os.environ.get("LF_COMPARE", "1") != "0" and not (rec.get("anim") or rec.get("deep"))) else None     # 비교 카드 전체 끄기
    if cmp_ and len(cmp_.get("rows") or []) >= 2 and dur > 25:
        t0 = B.time_at_fraction(0.55, timings)
        try:
            if int(rec.get("compare_at") or 0) >= 1:
                t0 = sent_time(min(int(rec["compare_at"]), len(sents)))
        except (TypeError, ValueError):
            pass
        cd = min(8.0, max(5.0, 2.2 * len(cmp_["rows"]) + 1.5))
        t0 = max(8.0, min(t0, dur - cd - 3.0))
        cmp_win = (t0, t0 + cd)
        stages = compare_imgs(cmp_)
        times = [t0] + [t0 + 0.8 + 1.1 * k for k in range(len(stages) - 1)]
        for k, st_ in enumerate(stages):
            e_ = times[k + 1] if k + 1 < len(stages) else t0 + cd
            ovs.append(Ov(st_, times[k], e_, fi=0.4 if k == 0 else 0.0, fo=0.4 if k == len(stages) - 1 else 0.0))

    ig_win = None
    try:   # 인포그래픽 카드: 해당 문장 시점에 화면 전체로 (현재 대본과 대조해 안 맞으면 생략)
        import infographic as IG
        g_ = None if (rec.get("anim") or rec.get("deep")) else IG.active(rec)      # 직접 만든 움직이는 그래픽(anim)이 있으면 자동 인포그래픽은 쓰지 않는다(겹침 방지)
        g_ok = IG.verify(g_, rec.get("narration", "")) if g_ else None
        if g_ok and dur > 20:
            n_ = max(1, min(int(g_.get("s") or 1), len(sents)))
            t0 = B.time_at_fraction(cum[n_ - 1] / total_chars, timings) + 0.2
            gd = max(IG.read_seconds({**g_, "rows": g_ok["rows"], "title": g_ok["title"]}), min(float(g_.get("dur") or 6), 9.0))
            gd = min(gd, max(4.0, dur - 6.0))
            t0 = max(4.0, min(t0, dur - gd - 2.0))
            if cmp_win and t0 < cmp_win[1] + 0.5 and t0 + gd > cmp_win[0] - 0.5:
                t0 = cmp_win[1] + 0.8 if cmp_win[1] + 0.8 + gd < dur - 1.5 else None
            if t0 is not None:
                spec_ = dict(g_, rows=g_ok["rows"], title=g_ok["title"], kind=g_ok["kind"])
                ovs.append(Ov(IG.screen_layer(spec_), t0, t0 + gd, fi=0.4, fo=0.4))
                ig_win = (t0, t0 + gd)
    except Exception as e_:
        print(f"    [인포그래픽 건너뜀] {type(e_).__name__}: {e_}", flush=True)

    vis_win = []
    try:   # 대사에 맞춘 작은 시각 자료: 인물/물건 사진, 위치 지도, 분쟁(VS) / 협상(갈라짐)
        import lf_visuals as VS
        for v_ in sorted(rec.get("visuals") or [], key=lambda v: int(v.get("sentence", 1) or 1)):
            n_ = max(1, min(int(v_.get("sentence", 1) or 1), len(sents)))
            t0 = needle_time(n_, v_.get("at", "")) + 0.1
            vd = float(v_.get("dur") or (5.5 if v_.get("type") in ("versus", "split") else 3.6))
            vd = min(vd, max(2.0, dur - t0 - 0.8))
            if t0 > dur - 2.5 or any(a - 0.3 < t0 < b + 0.3 for a, b in vis_win + ([ig_win] if ig_win else []) + ([cmp_win] if cmp_win else [])):
                continue
            typ = v_.get("type")
            if typ == "inset":
                p_ = VS.wiki_thumb(v_["wiki"], v_.get("lang", "en")) if v_.get("wiki") else (Path(v_["path"]) if v_.get("path") else None)
                frames = VS.inset(Image.open(p_), v_.get("caption", "")) if p_ and Path(p_).exists() else None
            elif typ == "locmap":
                frames = VS.locmap(item, idx, v_.get("caption", ""))
            elif typ == "versus":
                frames = VS.versus(v_["left"], v_["right"])
            elif typ == "split":
                frames = VS.split(v_.get("title", ""), v_["left"], v_["right"], v_.get("shape", "island"))
            else:
                frames = None
            if not frames:
                continue
            for k_, (dt, lay_) in enumerate(frames):
                e_ = t0 + (frames[k_ + 1][0] if k_ + 1 < len(frames) else vd)
                ovs.append(Ov(lay_, t0 + dt, min(e_, t0 + vd), fo=0.3 if k_ == len(frames) - 1 else 0.0))
            vis_win.append((t0, t0 + vd))
    except Exception as e_:
        print(f"    [시각 자료 건너뜀] {type(e_).__name__}: {e_}", flush=True)

    anim_win = []
    try:   # 움직이는 인포그래픽(숫자·막대·타임라인·지도 이동선): 정한 문장 구간 동안 화면을 채운다(현재 대본과 대조, 안 맞으면 생략)
        import anim_info as AI
        for a_ in rec.get("anim") or []:
            if a_.get("on") is False or not AI.verify(a_, narr):
                continue
            s_ = max(1, min(int(a_.get("s") or 1), len(sents)))
            e_ = max(s_, min(int(a_.get("e") or s_), len(sents)))
            t0 = sent_time(s_)
            t1 = min(dur, (sent_time(e_ + 1) if e_ < len(sents) else dur))
            t1 = min(max(t1, t0 + 3.0), dur)
            if t1 - t0 >= 2.5:
                anim_win.append((t0, t1, a_))
    except Exception as e_:
        print(f"    [움직이는 그래픽 건너뜀] {type(e_).__name__}: {e_}", flush=True)
    if anim_win:
        print(f"    움직이는 그래픽 {len(anim_win)}개: " + ", ".join(f"{a['kind']} {t0:.0f}~{t1:.0f}s" for t0, t1, a in anim_win), flush=True)

    busy_ = list(anim_win and [(a, b) for a, b, _ in anim_win]) + list(vis_win) + ([ig_win] if ig_win else []) + ([cmp_win] if cmp_win else [])
    term_win = []
    for tm_ in sorted(rec.get("terms") or [], key=lambda x: int(x.get("sentence", 1) or 1)):    # 전문 용어 설명 카드: 어떤 그래픽과도 겹치지 않을 때만, 겹칠 구간은 잘라서
        try:
            n_ = max(1, min(int(tm_.get("sentence", 1)), len(sents)))
            t0 = needle_time(n_, tm_.get("at", "")) + 0.1
            if any(a - 0.3 < t0 < b + 0.3 for a, b in busy_):
                nb_ = [b for a, b in busy_ if a - 0.3 < t0 < b + 0.3]
                t0 = max(nb_) + 0.4            # 그래픽이 끝난 직후로 미룸
            _rd = min(9.0, max(4.0, 2.2 + 0.13 * len(re.sub(r"\s+", "", str(tm_.get('term', '')) + str(tm_.get('desc', ''))))))     # 글자 수에 맞춰 읽을 시간
            t1 = min(t0 + _rd, dur - 0.3)
            nxt_ = [a for a, b in busy_ + term_win if a > t0]
            if nxt_:
                t1 = min(t1, min(nxt_) - 0.4)
            if any(a - 0.3 < t0 < b + 0.3 for a, b in term_win):
                t0 = max(b for a, b in term_win if a - 0.3 < t0 < b + 0.3) + 0.4
            if t1 - t0 < 2.5 or t0 > dur - 2.5:
                continue
            ovs.append(Ov(term_img(tm_["term"], tm_["desc"], tm_.get("term_en", ""), tm_.get("desc_en", "")), t0, t1, fi=0.3, fo=0.4, slide=80))
            term_win.append((t0, t1))
        except Exception as e_:
            print(f"    [용어 설명 건너뜀] {type(e_).__name__}: {e_}", flush=True)
    if term_win:
        print("    용어 카드: " + ", ".join(f"{a:.0f}~{b:.0f}s" for a, b in term_win), flush=True)

    kws_ = sorted(rec.get("keywords") or [], key=lambda k: int(k["sentence"]))
    max_kw = max(2, int(round(dur / 35.0)))          # 약 35초에 1개 (110초 챕터면 3개): 필요한 만큼만
    if len(kws_) > max_kw:                           # 많으면 처음·끝을 포함해 고르게 솎아냄
        keep_ = sorted({round(i * (len(kws_) - 1) / (max_kw - 1)) for i in range(max_kw)})
        kws_ = [kws_[i] for i in keep_]
    last_end = 0.0
    for kw in kws_:
        n_ = int(kw["sentence"])
        if not (1 <= n_ <= len(sents)):
            continue
        _nd = kw.get("at") or max(re.split(r"\s+", str(kw["text"]).replace("*", "")), key=len)
        t0 = max(0.0, needle_time(n_, _nd) - 0.15)       # 해당 단어가 말해지는 순간에 맞춰 띄움
        if t0 < last_end + 2.2 or t0 > dur - 2.0:
            continue
        if cmp_win and cmp_win[0] - 1.0 < t0 < cmp_win[1] + 0.3:
            continue
        if ig_win and ig_win[0] - 1.0 < t0 < ig_win[1] + 0.3:
            continue
        if any(a - 1.0 < t0 < b + 0.3 for a, b in vis_win):
            continue
        if any(a - 1.0 < t0 < b + 0.3 for a, b, _ in anim_win):
            continue
        if any(a - 0.8 < t0 < b + 0.3 or a - 0.3 < t0 + 2.8 < b for a, b in term_win):
            continue
        layer, _pos = keyword_img(kw["text"], kw.get("en", ""))
        kd = min(2.8, dur - t0 - 0.2)
        ovs.append(Ov(layer, t0, t0 + kd, fi=0.25, fo=0.3, slide=90))
        last_end = t0 + kd

    cues = chunk_cues(timings, dur) if os.environ.get("LF_CAP", "chunk") == "chunk" else wide_cues(timings, dur)
    cap_y = H - 36 - CAP_IMG_H
    if burn:
        for a, b, text in cues:
            ovs.append(Ov(Image.fromarray(caption_img(text), "RGBA"), a, b, y=cap_y))

    def make_frame(t):
        t = min(t, max(0.0, dur - 1e-3))
        fr = bg.get_frame(t).copy()
        for (a0, b0), rgb, al in zip(bands, hud_rgb, hud_a):
            reg = fr[a0:b0].astype(np.float32)
            fr[a0:b0] = (reg * (1 - al) + rgb * al).astype(np.uint8)
        for a0, b0, sp in anim_win:
            if a0 <= t < b0:
                fr = _anim_canvas(sp, t - a0, b0 - a0, fr)
                break
        for o in ovs:
            o.apply(fr, t)
        return fr

    final = VideoClip(make_frame, duration=dur).set_audio(audio)
    write_clip(final, out_path)
    close_all(final, audio)
    close_videos()
    return dur, cues, srcs[0]
