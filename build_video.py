# build_video.py (클라우드용: 정사각형 이미지 + 헐코리아 스타일 레이아웃, 이미지 없으면 대체 카드)
# -*- coding: utf-8 -*-

import argparse
import json
import os
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import textfix  # noqa: F401  (글꼴에 없는 하이픈 등을 네모칸 대신 안전한 글자로)

# Pillow compatibility
if not hasattr(Image, "ANTIALIAS"):
    try:
        Image.ANTIALIAS = Image.Resampling.LANCZOS
    except AttributeError:
        pass

from moviepy.editor import (
    AudioFileClip,
    CompositeVideoClip,
    ImageClip,
    VideoClip,
)

from layout import IMG_BOX, SUBTITLE_Y, make_template, make_corner_overlay
from common import split_sentences, strip_marks, visual_dir, credit_label
from scenes import scene_groups, item_scene_count, used_scene_count
import subtitles
import overlays


BASE_DIR = Path(__file__).resolve().parent
FACTS_DB = BASE_DIR / "facts_db.json"

VIDEO_DIR = BASE_DIR / "videos"
AUDIO_DIR = BASE_DIR / "audio"
VISUAL_DIR = BASE_DIR / "visuals"

W, H = 1080, 1920
FPS = 30
SCENE_COUNT = 6

# 레이아웃 설정 (CLI 인자로 덮어씀)
LAYOUT_CFG = {
    "channel": "채널명",
    "handle": "@handle",
    "avatar": None,
    "credit": "",    # 비우면 country 사용
}



def tv_effect(clip, dur, on_t=0.5, off_t=0.55):
    """옛날 TV처럼: 시작은 가운데 가는 빛줄이 위아래로 열리며 켜지고, 끝은 위아래로 닫혀 줄이 되었다가 점으로 사라지며 꺼진다."""
    H_, W_ = H, W
    ease = lambda x: 1 - (1 - min(1.0, max(0.0, x))) ** 3

    def apply(gf, t):
        fr = gf(t)
        if t >= on_t and t <= dur - off_t:
            return fr
        out = np.zeros_like(fr)
        cy = H_ // 2
        if t < on_t:                                   # 켜짐
            p = t / on_t
            if p < 0.25:                               # 가는 줄이 가로로 펴짐
                half_w = int(W_ / 2 * ease(p / 0.25))
                out[cy - 3:cy + 3, W_ // 2 - half_w:W_ // 2 + half_w] = 255
                return out
            q = ease((p - 0.25) / 0.75)                # 위아래로 열림
            half_h = max(3, int(H_ / 2 * q))
            out[cy - half_h:cy + half_h] = fr[cy - half_h:cy + half_h]
            glow = (1 - q) * 0.8                       # 처음엔 밝게 번쩍
            if glow > 0.01:
                seg = out[cy - half_h:cy + half_h].astype(np.float32)
                out[cy - half_h:cy + half_h] = np.clip(seg + (255 - seg) * glow, 0, 255).astype(np.uint8)
            return out
        p = (t - (dur - off_t)) / off_t                # 꺼짐
        if p < 0.6:                                    # 위아래로 닫힘
            q = ease(p / 0.6)
            half_h = max(3, int(H_ / 2 * (1 - q)))
            out[cy - half_h:cy + half_h] = fr[cy - half_h:cy + half_h]
            glow = q * 0.8
            seg = out[cy - half_h:cy + half_h].astype(np.float32)
            out[cy - half_h:cy + half_h] = np.clip(seg + (255 - seg) * glow, 0, 255).astype(np.uint8)
            return out
        q = ease((p - 0.6) / 0.4)                      # 줄이 가운데 점으로 줄어듦
        half_w = int(W_ / 2 * (1 - q))
        if half_w > 2:
            out[cy - 3:cy + 3, W_ // 2 - half_w:W_ // 2 + half_w] = int(255 * (1 - q * 0.5))
        return out

    return clip.fl(apply)


def split_title(item):
    """제목을 2줄로 나눈다. item에 title_line1/title_line2가 있으면 그대로 사용."""
    l1, l2 = item.get("title_line1"), item.get("title_line2")
    if l1 and l2:
        return str(l1), str(l2)

    # 제목이 없을 때: 한글이 있는 후보를 우선 사용 (topic/hook이 영어인 항목 대비)
    def has_hangul(x):
        return bool(re.search(r"[가-힣]", str(x or "")))

    cand = next((item.get(k) for k in ("title", "topic", "hook") if has_hangul(item.get(k))), None)
    if not cand:
        narr = " ".join(str(item.get("narration") or "").split())
        first = re.split(r"(?<=[.!?。！？])\s+", narr)[0] if narr else ""
        cand = first[:24] if first else (item.get("topic") or safe_country(item))
    t = " ".join(str(cand).split())
    words = t.split(" ")
    if len(words) >= 2:
        best = min(
            range(1, len(words)),
            key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))),
        )
        return " ".join(words[:best]), " ".join(words[best:])
    half = (len(t) + 1) // 2
    return t[:half], t[half:]


def load_db():
    if not FACTS_DB.exists():
        raise FileNotFoundError(f"facts_db.json 없음: {FACTS_DB}")

    with open(FACTS_DB, "r", encoding="utf-8") as f:
        return json.load(f)


def save_db(db):
    with open(FACTS_DB, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def get_items(db):
    if isinstance(db, list):
        return db
    if isinstance(db, dict):
        if isinstance(db.get("facts"), list):
            return db["facts"]
        if isinstance(db.get("items"), list):
            return db["items"]
    raise ValueError("facts_db.json의 구조를 찾을 수 없습니다.")


def safe_country(item):
    raw = str(
        item.get("country")
        or item.get("나라")
        or item.get("title")
        or "unknown"
    ).strip()
    # NFKC 정규화로 특수 공백류(좁은 줄바꿈방지공백 등)를 일반 공백으로 통일
    # (generate_visuals*.py의 folder_name()과 동일한 방식으로 맞춰야 폴더를 찾음)
    import unicodedata
    normalized = unicodedata.normalize("NFKC", raw).strip()
    return re.sub(r"\s+", " ", normalized)


def safe_filename(text):
    return re.sub(r'[<>:"/\\|?*]', "_", str(text)).strip()


def get_audio_path(item, idx):
    p = item.get("audio_path_v2")
    if p and Path(p).exists():
        return Path(p)

    candidates = [
        AUDIO_DIR / f"{idx:04d}_{safe_country(item)}_v2.mp3",
        AUDIO_DIR / f"{idx:04d}_{safe_country(item)}.mp3",
    ]

    for c in candidates:
        if c.exists():
            return c

    # Windows 경로가 DB에 저장되어 있어도 파일명만 맞으면 찾는다.
    for c in AUDIO_DIR.glob(f"{idx:04d}_*.mp3"):
        if "_v2" in c.stem or not any("_v2" in x.stem for x in AUDIO_DIR.glob(f"{idx:04d}_*.mp3")):
            return c

    return None


def get_timing_path(item, idx):
    p = item.get("timing_path_v2")
    if p and Path(p).exists():
        return Path(p)

    c = AUDIO_DIR / f"{idx:04d}_{safe_country(item)}_v2_timing.json"
    if c.exists():
        return c

    for c in AUDIO_DIR.glob(f"{idx:04d}_*_v2_timing.json"):
        return c

    return None


def get_visual_paths(idx, item):
    """scene_01~06.png 경로 목록 (없는 파일도 경로는 돌려줌 - 장면별로 대체 카드 사용)."""
    d = visual_dir(BASE_DIR, idx, item)
    for cand in (d, d.parent / (d.name + "_clean")):
        paths = [cand / f"scene_{n:02d}.png" for n in range(1, item_scene_count(item) + 1)]
        if all(p.exists() for p in paths):
            return paths
    return [d / f"scene_{n:02d}.png" for n in range(1, item_scene_count(item) + 1)]


def load_timings(path, audio_duration, script_text):
    if path and path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            sentences = data.get("sentences", [])
            result = []

            for s in sentences:
                start = float(s.get("start", 0))
                end = float(s.get("end", 0))
                text = str(s.get("text", "")).strip()

                if end > start and text:
                    row = {
                        "start": max(0.0, start),
                        "end": min(audio_duration, end),
                        "text": text,
                    }
                    if s.get("words"):      # 랩 소재: 단어별 시작 시각 (한 단어씩 박히는 자막용)
                        row["words"] = s["words"]
                    result.append(row)

            if result:
                return result
        except Exception as e:
            print(f"timing JSON 읽기 실패 → fallback: {e}")

    # timing JSON이 없을 경우 문장 길이 기반 fallback
    import re

    parts = [
        x.strip()
        for x in re.split(r"(?<=[.!?。！？])\s+|\n+", script_text or "")
        if x.strip()
    ]

    if not parts:
        parts = [script_text or ""]

    weights = [max(1, len(x)) for x in parts]
    total = sum(weights)

    result = []
    cur = 0.0

    for i, text in enumerate(parts):
        dur = audio_duration * weights[i] / total
        end = audio_duration if i == len(parts) - 1 else cur + dur

        result.append({
            "start": cur,
            "end": end,
            "text": text,
        })
        cur = end

    return result


def short_caption(text, max_chars=25):
    text = " ".join(str(text).split())

    # 이미 짧으면 그대로
    if len(text) <= max_chars:
        return text

    # 쉼표/조사 등에서 자연스럽게 줄이기
    for sep in ["。", ".", "!", "?", "！", "？", ",", "，"]:
        if sep in text:
            left = text.split(sep)[0].strip()
            if 8 <= len(left) <= max_chars:
                return left

    return text[:max_chars].rstrip() + "…"


def find_font(size, bold=False, role=None):
    if role:
        import fonts as _F
        _p = _F.role_path(role)
        if _p:
            return _p
    candidates = []

    if bold:
        candidates += [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
            r"C:\Windows\Fonts\malgunbd.ttf",
        ]
    else:
        candidates += [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            r"C:\Windows\Fonts\malgun.ttf",
        ]

    for p in candidates:
        if os.path.exists(p):
            return p

    return None


HL_COLOR = (255, 226, 0)      # 강조 단어 (노랑)
HL_BASE = (255, 255, 255)     # 나머지 단어 (흰색)
CAP_W, CAP_H = IMG_BOX[2] - IMG_BOX[0], 360


def parse_marked(text):
    """'Chicken to a *bench*?' -> [('Chicken', False), ('to', False), ('a', False), ('bench?', True)]
    별표 바로 뒤에 공백 없이 붙은 글자(물음표 등)는 앞 단어에 붙인다."""
    words = []
    glue = False  # 앞 조각이 공백 없이 끝났는가
    for part in re.split(r"(\*[^*]+\*)", str(text)):
        if not part:
            continue
        hl = len(part) > 2 and part.startswith("*") and part.endswith("*")
        body = part.strip("*") if hl else part
        toks = body.split()
        if not toks:
            glue = False
            continue
        if glue and words and not body[:1].isspace():
            w0, h0 = words[-1]
            words[-1] = (w0 + toks[0], h0 or hl)
            toks = toks[1:]
        words.extend((w, hl) for w in toks)
        glue = not body[-1:].isspace()
    return words


HL_DEFAULT_STYLE = {"effect": "페이드", "scale": 1.0, "x": 50, "y": None, "color_hl": "#FFE200", "color_base": "#FFFFFF",
                    "stroke": "#000000", "font": ""}


CAP_TOP = False


def hl_style(item, mode=None):
    """핵심 문구 모양: item['highlight_style'] 이 기본값 위에 덮어씀. y 가 없으면 방식에 따라 기본 위치(아래쪽 / 둘 다일 땐 이미지 위쪽)."""
    st = dict(HL_DEFAULT_STYLE)
    st.update({k: v for k, v in (item.get("highlight_style") or {}).items() if v not in (None, "")})
    if st.get("y") is None:
        mode = mode or subtitles.caption_mode()
        st["y"] = round((IMG_BOX[1] + 110) / H * 100, 1) if (mode == "script_hl" and not CAP_TOP) else round((IMG_BOX[3] - 105) / H * 100, 1)
    return st


def make_highlight_image(text, style=None, crop=False):
    """핵심 문구를 크게 (최대 2줄, 글자 수가 달라도 자동으로 크기 조절) 그린 RGBA 배열.
    *별표* 단어는 노랑, 나머지는 흰색 (별표가 없으면 전부 노랑). 굵은 검정 테두리."""
    stl = style or {}
    import fonts as _F
    from overlays import _rgb
    c_hl, c_base = _rgb(stl.get("color_hl"), HL_COLOR), _rgb(stl.get("color_base"), HL_BASE)
    c_stroke = _rgb(stl.get("stroke") or "#000000", (0, 0, 0))
    sc = float(stl.get("scale") or 1.0)
    fpath = _F.path(stl.get("font")) if stl.get("font") else None
    img = Image.new("RGBA", (CAP_W, CAP_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    words = parse_marked(text)
    if not words:
        return np.array(img)

    any_hl = any(hl for _, hl in words)
    max_w = CAP_W - 110

    def wrap(font, items, space):
        lines, cur, cur_w = [], [], 0.0
        for w, hl in items:
            ww = draw.textlength(w, font=font)
            add = ww if not cur else space + ww
            if cur and cur_w + add > max_w:
                lines.append(cur)
                cur, cur_w = [(w, hl)], ww
            else:
                cur.append((w, hl))
                cur_w += add
        if cur:
            lines.append(cur)
        return lines

    font, size, lines, space = None, 0, [], 0
    for size in range(max(24, int(124 * sc)), max(20, int(56 * sc)) - 1, -4):
        fp = fpath or find_font(size, bold=True, role="sub")
        font = ImageFont.truetype(fp, size) if fp else ImageFont.load_default()
        space = draw.textlength(" ", font=font)
        lines = wrap(font, words, space)
        if len(lines) <= 2 and all(draw.textlength(w, font=font) <= max_w for w, _ in words):
            break
    else:
        # 공백 없이 아주 긴 문구: 글자 단위로 줄바꿈
        space = 0
        lines = wrap(font, [(ch, hl) for w, hl in words for ch in w], 0)[:2]

    stroke = max(7, size // 9)
    asc, desc = font.getmetrics()
    lh = asc + desc + 6
    y = CAP_H - lh * len(lines) - 16  # 아래쪽 기준으로 정렬 (1줄/2줄 모두 바닥선 일정)

    for line in lines:
        total = sum(draw.textlength(w, font=font) for w, _ in line) + space * (len(line) - 1)
        x = (CAP_W - total) / 2
        for w, hl in line:
            color = c_hl if (hl or not any_hl) else c_base
            draw.text((x, y), w, font=font, fill=color + (255,),
                      stroke_width=stroke, stroke_fill=c_stroke + (255,))
            x += draw.textlength(w, font=font) + space
        y += lh
    if crop:
        bb = img.getbbox()
        if bb:
            img = img.crop((max(0, bb[0] - 6), max(0, bb[1] - 6), min(CAP_W, bb[2] + 6), min(CAP_H, bb[3] + 6)))
    return np.array(img) if not crop else img


def make_scrim(h=470, max_alpha=165):
    """이미지 아래쪽을 살짝 어둡게 (사진이 밝아도 큰 글자가 읽히도록)."""
    bw = IMG_BOX[2] - IMG_BOX[0]
    arr = np.zeros((h, bw, 4), dtype=np.uint8)
    alpha = (np.linspace(0, 1, h) ** 1.7 * max_alpha).astype(np.uint8)
    arr[..., 3] = alpha[:, None]
    return arr


def _nospace(t):
    return len(re.sub(r"\s+", "", str(t)))


def time_at_fraction(frac, timings):
    """대본 글자 수 비율(0~1) -> 실제 음성 시간(초). TTS 문장 경계 안에서는 선형 보간."""
    total = sum(_nospace(t["text"]) for t in timings)
    if total == 0 or not timings:
        return 0.0
    target, acc = frac * total, 0
    for t in timings:
        n = _nospace(t["text"])
        if acc + n >= target and n > 0:
            return t["start"] + (target - acc) / n * (t["end"] - t["start"])
        acc += n
    return timings[-1]["end"]


def highlight_cues(item, timings, audio_duration, narration):
    """[(시작, 끝, 문구)] 목록. highlights가 있으면 그 문구가 해당 문장이 읽히는 동안 나온다.
    highlights가 아예 없으면(None) 문장을 짧게 줄여 대체하고, 빈 리스트([])면 표시하지 않는다."""
    hl = item.get("highlights")
    if hl is None:
        print("  핵심 문구 없음 -> 대본 문장을 짧게 줄여 표시")
        return [
            (max(0.0, t["start"]), min(audio_duration, t["end"]), short_caption(t["text"], 14))
            for t in timings if t["end"] > t["start"]
        ]
    if not hl:
        return []

    sents = split_sentences(narration)
    total = sum(_nospace(x) for x in sents) or 1
    cum = [0]
    for x in sents:
        cum.append(cum[-1] + _nospace(x))

    cues = []
    for h in sorted(hl, key=lambda h: h["s"]):
        n = h["s"]
        if not (1 <= n <= len(sents)):
            continue
        st = time_at_fraction(cum[n - 1] / total, timings)
        en = time_at_fraction(cum[n] / total, timings)
        cues.append([st, en, h["text"]])

    for k, c in enumerate(cues):  # 최소 1.4초는 보이게, 다음 문구 시작 전까지
        nxt = cues[k + 1][0] if k + 1 < len(cues) else audio_duration
        c[1] = min(max(c[1], c[0] + 1.4), nxt, audio_duration)
    return [tuple(c) for c in cues if c[1] > c[0]]


def prepare_scene_image(path):
    """이미지를 IMG_BOX(정사각형) 크기로 중앙 크롭한 RGB 배열로 변환."""
    if not path.exists():
        raise FileNotFoundError(f"이미지 없음: {path}")

    from PIL import ImageOps
    bw, bh = IMG_BOX[2] - IMG_BOX[0], IMG_BOX[3] - IMG_BOX[1]

    with Image.open(path) as im:
        im = im.convert("RGB")
        # 세로 이미지는 얼굴이 위쪽에 있는 경우가 많아 크롭 중심을 약간 위로
        im = ImageOps.fit(im, (bw, bh), Image.Resampling.LANCZOS, centering=(0.5, 0.35))
        return np.asarray(im, dtype=np.uint8).copy()


# ------------------------------------------------------------------
# 이미지 박스 모션 (Ken Burns 강화 + 장면 간 크로스페이드)
# ------------------------------------------------------------------
# 줌 크기: 0.12 = 최대 12% 확대 (눈에 띄는 정도). 0이면 정지 화면.
ZOOM = 0.18
# 장면 전환 크로스페이드 길이(초). 0이면 하드컷.
XFADE = 0.25

# (줌 시작, 줌 끝, 팬X 시작, 팬X 끝, 팬Y 시작, 팬Y 끝)
#  - 줌 값은 ZOOM에 대한 비율(0~1), 팬 값은 -1~1 (좌/위 = -1, 우/아래 = +1)
MOTIONS = [
    (0, 1, 0, 0, 0, 0),     # 중앙 줌인
    (1, 1, -1, 1, 0, 0),    # 좌 -> 우 팬
    (1, 0, 0, 0, 0, 0),     # 중앙 줌아웃
    (0, 1, 0, 0, 1, -1),    # 줌인 + 위로 이동
    (1, 1, 1, -1, 0, 0),    # 우 -> 좌 팬
    (1, 0, 0, 0, -1, 1),    # 줌아웃 + 아래로 이동
]


def _smooth(p):
    p = min(max(p, 0.0), 1.0)
    return p * p * (3 - 2 * p)


def render_motion_frame(src, scene_index, p, zoom, motion=None):
    """src(PIL, 박스 크기)에서 진행도 p(0~1)에 해당하는 크롭 프레임을 만든다.
    motion(dict, camera.py)이 있으면 장면 내용에 맞춘 무빙, 없으면 예전 6가지 순환."""
    bw, bh = src.size
    if motion:
        import camera as CAM
        e = CAM.ease(motion.get("ease"), p)
        za, zb = motion["z"]
        s = 1.0 + zoom * motion.get("gain", 1.0) * (za + (zb - za) * e)
        px = motion["px"][0] + (motion["px"][1] - motion["px"][0]) * e
        py = motion["py"][0] + (motion["py"][1] - motion["py"][0]) * e
        sh = motion.get("shake", 0.0)
        if sh:                                  # 미세 핸드헬드: 서로 다른 주기의 사인 합 (결정적이라 재생성해도 같음)
            import math
            px += sh * 20 * (math.sin(p * 53.0 + scene_index) * 0.6 + math.sin(p * 97.0) * 0.4)
            py += sh * 20 * (math.sin(p * 61.0 + 1.3) * 0.6 + math.sin(p * 113.0) * 0.4)
            px, py = max(-1, min(1, px)), max(-1, min(1, py))
    else:
        za, zb, pxa, pxb, pya, pyb = MOTIONS[scene_index % len(MOTIONS)]
        e = _smooth(p)
        s = 1.0 + zoom * (za + (zb - za) * e)
        px = pxa + (pxb - pxa) * e
        py = pya + (pyb - pya) * e

    cw, ch = bw / s, bh / s
    sx, sy = (bw - cw) / 2, (bh - ch) / 2
    l = min(max(sx * (1 + px), 0.0), bw - cw)
    t = min(max(sy * (1 + py), 0.0), bh - ch)
    return src.resize((bw, bh), Image.Resampling.BICUBIC, box=(l, t, l + cw, t + ch))


PLACEHOLDER_COLORS = [
    ((40, 60, 140), (110, 70, 200)),
    ((20, 110, 120), (40, 170, 140)),
    ((150, 60, 90), (220, 110, 90)),
    ((50, 80, 60), (110, 150, 80)),
    ((90, 50, 140), (190, 80, 170)),
    ((30, 70, 110), (60, 140, 190)),
]


def make_placeholder_scene(n, country, topic):
    """장면 이미지가 없을 때 쓰는 그라데이션 카드 (국가명 + 주제)."""
    bw, bh = IMG_BOX[2] - IMG_BOX[0], IMG_BOX[3] - IMG_BOX[1]
    c1, c2 = PLACEHOLDER_COLORS[(n - 1) % len(PLACEHOLDER_COLORS)]
    t = np.linspace(0, 1, bh, dtype=np.float32)[:, None, None]
    grad = (np.array(c1, np.float32) * (1 - t) + np.array(c2, np.float32) * t)
    arr = np.repeat(grad, bw, axis=1).astype(np.uint8)
    im = Image.fromarray(arr)
    d = ImageDraw.Draw(im)

    def fit(text, start, bold=True):
        size = start
        while size > 30:
            fp = find_font(size, bold)
            f = ImageFont.truetype(fp, size) if fp else ImageFont.load_default()
            if d.textlength(text, font=f) <= bw - 120:
                return f
            size -= 4
        return f

    f1 = fit(country, 150)
    d.text(((bw - d.textlength(country, font=f1)) / 2, bh * 0.14), country, font=f1,
           fill=(255, 255, 255), stroke_width=3, stroke_fill=(0, 0, 0))
    if topic:
        f2 = fit(topic, 60, bold=False)
        d.text(((bw - d.textlength(topic, font=f2)) / 2, bh * 0.14 + 180), topic, font=f2,
               fill=(235, 235, 245))
    return im


def load_scene_sources(visual_paths, country, topic):
    """장면마다 이미지가 있으면 사용하고, 없거나 깨졌으면 그 장면만 대체 카드로 채운다."""
    srcs, real = [], 0
    for n, p in enumerate(visual_paths, start=1):
        if p.exists():
            try:
                srcs.append(Image.fromarray(prepare_scene_image(p)))
                real += 1
                continue
            except Exception as e:
                print(f"  scene_{n:02d} 이미지 읽기 실패 -> 대체 카드: {e}")
        srcs.append(make_placeholder_scene(n, country, topic))
    return srcs, real


def lead_images(paths):
    """앞에서부터 연속으로 있는 장면 이미지 개수"""
    k = 0
    for p in paths:
        if not Path(p).exists():
            break
        k += 1
    return k


def _img_segments(img_map, nsent):
    """문장별 이미지 배치 -> [(문장 번호, 문장 안 위치 0~1, 이미지 번호)]
    배치 항목은 이미지 번호 하나(3) 또는 여러 장([3, 4], 그 문장을 시간순으로 균등하게 나눠 차례로 보여 줌). 같은 이미지가 이어지면 한 구간."""
    if not isinstance(img_map, (list, tuple)) or len(img_map) != nsent or not nsent:
        return None
    segs = []
    try:
        for i, v in enumerate(img_map, 1):
            lst = [int(x) for x in (v if isinstance(v, (list, tuple)) else [v])]
            if not lst or any(x < 1 for x in lst):
                return None
            for k, im in enumerate(lst):
                if segs and segs[-1][2] == im:
                    continue
                segs.append((i, k / len(lst), im))
    except (TypeError, ValueError):
        return None
    return segs


def scene_order(item, narration):
    """직접 정한 문장별 이미지 배치가 있으면 장면 순서(이미지 번호-1 목록), 없으면 None"""
    segs = _img_segments((item or {}).get("scene_img"), len(split_sentences(narration)))
    return [v - 1 for _a, _f, v in segs] if segs else None


def apply_scene_order(srcs, item, narration):
    order = scene_order(item, narration)
    if not order or not srcs:
        return srcs
    return [srcs[min(i, len(srcs) - 1)] for i in order]


def scene_starts(narration, timings, audio_duration, n=6, min_len=1.6, n_img=None, sent_map=None, img_map=None):
    """장면 시작 시각 목록. 장면 k는 대본의 k번째 문장 묶음을 읽는 동안 보인다.
    (핵심 문구와 같은 방식으로 글자 수 비율 -> 실제 음성 시간으로 환산)
    n_img: 실제로 있는 이미지 수. 문장 묶음 수보다 이미지가 많으면(직접 넣은 사진 등) 남는 이미지도 쓰도록 글자 수 비율로 균등하게 나눈다."""
    sents = split_sentences(narration)
    groups = scene_groups(sents, n)
    segs_ = _img_segments(img_map, len(sents)) if sents and timings else None
    if segs_:   # 문장마다 직접 고른 이미지: 이미지가 바뀌는 문장에서 장면이 바뀐다 (같은 이미지가 이어지면 한 장면)
        tot_ = sum(_nospace(x) for x in sents) or 1
        cm_ = [0]
        for x in sents:
            cm_.append(cm_[-1] + _nospace(x))
        st_ = [0.0] + [time_at_fraction((cm_[a - 1] + f_ * (cm_[a] - cm_[a - 1])) / tot_, timings) for a, f_, _v in segs_[1:]]
        for i in range(1, len(st_)):
            st_[i] = max(st_[i], st_[i - 1] + min_len)
        lim_ = audio_duration - min_len
        if st_[-1] > lim_ and st_[-1] > 0:   # 넘치면 비율로 줄여서라도 정한 장면 수는 유지
            st_ = [x * lim_ / st_[-1] for x in st_]
        return st_
    if sent_map and sents and timings:   # 직접 정한 배치: 이미지 i 는 sent_map[i] 번째 문장부터. 같은 문장에 여러 장이면 그 구간을 균등 분할
        try:
            mp = [int(x) for x in sent_map]
            lim = n_img if n_img else len(mp)
            mp = mp[:max(1, lim)]
            if all(1 <= x <= len(sents) for x in mp) and mp == sorted(mp):
                tot_ = sum(_nospace(x) for x in sents) or 1
                cm = [0]
                for x in sents:
                    cm.append(cm[-1] + _nospace(x))
                fr = []
                for i, v in enumerate(mp):
                    same = [j for j, w in enumerate(mp) if w == v]
                    nxt = next((w for w in mp[same[-1] + 1:] if w > v), None)
                    end_c = cm[nxt - 1] if nxt else cm[-1]
                    a_c = cm[v - 1]
                    fr.append((a_c + (end_c - a_c) * same.index(i) / len(same)) / tot_)
                fr[0] = 0.0
                st_ = [0.0] + [time_at_fraction(f, timings) for f in fr[1:]]
                for i in range(1, len(st_)):
                    st_[i] = max(st_[i], st_[i - 1] + min_len)
                if st_[-1] <= audio_duration - min_len:
                    return st_
        except (TypeError, ValueError):
            pass
    if n_img and groups and timings and len(groups) < min(n_img, n):
        k = max(len(groups), min(n_img, n, int(audio_duration / 2.5)))
        tot_ = sum(_nospace(x) for x in sents) or 1
        st_ = [0.0] + [time_at_fraction(i / k, timings) for i in range(1, k)]
        for i in range(1, len(st_)):
            st_[i] = max(st_[i], st_[i - 1] + min_len)
        if st_[-1] <= audio_duration - min_len:
            return st_
    if not groups or not timings:
        return [i * audio_duration / n for i in range(n)]
    total = sum(_nospace(x) for x in sents) or 1
    cum = [0]
    for x in sents:
        cum.append(cum[-1] + _nospace(x))
    starts = [0.0]
    for a, _b in groups[1:]:
        starts.append(time_at_fraction(cum[a - 1] / total, timings))
    # 너무 짧은 장면 방지 (단조 증가 + 최소 길이)
    for i in range(1, len(starts)):
        starts[i] = max(starts[i], starts[i - 1] + min_len)
    over = starts[-1] - (audio_duration - min_len)
    if over > 0:  # 뒤쪽이 넘치면 전체를 균등하게 당긴다
        starts = [i * audio_duration / len(starts) for i in range(len(starts))]
    return starts


def make_image_box_clip(srcs, audio_duration, zoom=None, xfade=None, starts=None, scene_texts=None):
    """장면 전체를 하나의 클립으로 만든다 (장면별 모션 + 장면 전환 크로스페이드).
    starts가 있으면 그 시각에 장면이 바뀌고, 없으면 같은 길이로 나눈다."""
    zoom = ZOOM if zoom is None else zoom
    xfade = XFADE if xfade is None else xfade

    n = len(srcs)
    if starts and len(starts) < n:       # 대본 문장이 적어 장면 묶음이 이미지 수보다 적으면 쓰이는 장면만 대본 시각에 맞춰 사용
        srcs, n = srcs[:len(starts)], len(starts)
    if not starts or len(starts) < n:
        starts = [i * audio_duration / n for i in range(n)]
    starts = list(starts[:n])
    ends = starts[1:] + [audio_duration]
    motions = None
    if scene_texts is not None:
        import camera as CAM
        if CAM.smart():
            motions = CAM.plan([scene_texts[k] if k < len(scene_texts) else "" for k in range(n)], [ends[k] - starts[k] for k in range(n)])
            print("카메라 무빙: " + ", ".join(f"{k + 1}:{m['name']}" for k, m in enumerate(motions)))

    def frame(t):
        i = n - 1
        for k in range(n):
            if t < ends[k]:
                i = k
                break
        sd = max(ends[i] - starts[i], 0.01)
        local = t - starts[i]
        xf = min(max(xfade, 0.0), sd * 0.4)
        cur = render_motion_frame(srcs[i], i, min(local / sd, 1.0), zoom, motions[i] if motions else None)
        if i > 0 and xf > 0 and local < xf:
            w = _smooth(local / xf)
            prev = render_motion_frame(srcs[i - 1], i - 1, 1.0, zoom, motions[i - 1] if motions else None)
            cur = Image.blend(prev, cur, w)
        return np.asarray(cur, dtype=np.uint8)

    return (
        VideoClip(frame, duration=audio_duration)
        .set_start(0)
        .set_position((IMG_BOX[0], IMG_BOX[1]))
    )


def infographic_overlay(idx, item, script, timings, audio_duration):
    """대본에서 뽑아 둔 인포그래픽(item["infographic"])을 이미지 얹기 항목으로 바꾼다. 없거나 꺼져 있으면 None.
    이미지 영역 가운데에 카드로 띄우고(위·아래 핵심 문구 자리는 비움), 정한 문장이 읽히는 시점에 나온다."""
    try:
        import infographic as IG
        g = IG.active(item)
        if not g:
            return None
        g_ok = IG.verify(g, script)      # 대본을 고쳐서 수치가 안 맞게 됐으면 넣지 않는다
        if not g_ok:
            print("  인포그래픽 건너뜀: 현재 대본과 맞지 않는 내용입니다 (UI에서 다시 만드세요)")
            return None
        g = dict(g, **{k: g_ok[k] for k in ("rows", "title", "kind")})
        import tempfile
        sents = split_sentences(script)
        total = sum(_nospace(x) for x in sents) or 1
        n = min(max(1, int(g.get("s") or 1)), max(1, len(sents)))
        _pos = os.environ.get("INFOGRAPHIC_POS", "corner").lower()      # corner(기본: 작게 우측 상단, 그 문장을 다 읽은 뒤) / center(예전: 가운데 크게, 그 문장 시작에)
        if _pos == "center":
            before = sum(_nospace(x) for x in sents[:n - 1])
            st = time_at_fraction(before / total, timings) + 0.15
        else:
            after = sum(_nospace(x) for x in sents[:n])
            st = time_at_fraction(after / total, timings) + 0.2             # 말이 끝난 뒤에 보여 준다 (말하는 동안 화면을 가리지 않음)
            st = max(st, audio_duration * 0.22)                           # 영상 첫 22%(대개 훅)는 항상 비움
        dur = float(g.get("dur") or 5.0)
        dur = max(2.0, min(dur, audio_duration - 0.5))
        st = max(0.0, min(st, audio_duration - 0.4 - dur))
        out = Path(tempfile.gettempdir()) / "shorts_infographics"
        out.mkdir(exist_ok=True)
        path = out / f"{idx}.png"
        IG.render(g, 960, 560).save(path)
        print(f"인포그래픽 적용({'가운데' if _pos == 'center' else '우측 상단'}): {IG.KINDS.get(g.get('kind'), g.get('kind'))} '{g.get('title', '')}' ({st:.1f}초부터 {dur:.1f}초)")
        if _pos == "center":
            yc = (IMG_BOX[1] + IMG_BOX[3]) / 2 / 1920 * 100
            return {"image": str(path), "start": st, "dur": dur, "x": 50, "y": yc, "width": 89, "effect": "팝", "radius": 30, "shadow": True, "border": "#FFFFFF", "bw": 5}
        wpct = 52                                                           # 화면 폭의 52% (약 560px), 이미지 영역의 오른쪽 위 모서리
        cw = 1080 * wpct / 100
        ch = cw * 560 / 960
        xc = (IMG_BOX[2] - 14 - cw / 2) / 1080 * 100
        yc = (IMG_BOX[1] + 14 + ch / 2) / 1920 * 100
        return {"image": str(path), "start": st, "dur": dur, "x": xc, "y": yc, "width": wpct, "effect": "팝", "radius": 22, "shadow": True, "border": "#FFFFFF", "bw": 4}
    except Exception as e:
        print(f"  인포그래픽 건너뜀 ({type(e).__name__}: {e})")
        return None


def key_photo_overlay(idx, item, audio_duration):
    """핵심 실제 사진을 최대 KEY_PHOTO_MAX(기본 3)장, 영상 중간중간 이미지 영역 아래쪽에 액자 카드로 잠깐씩 얹는다(좌우 번갈아). 없으면 []."""
    try:
        import key_photo
        if not key_photo.enabled(item):
            return []
        mx = int(os.environ.get("KEY_PHOTO_MAX", "3") or 3)
        paths = key_photo.fetch_many(item, idx, mx)
        out = []
        n = len(paths)
        for k, p in enumerate(paths):
            card = key_photo.card(p)
            st = audio_duration * (0.22 + 0.55 * k / max(n, 1)) if n > 1 else max(audio_duration * 0.32, 4.0)
            st = max(st, 3.5)
            dur = min(3.8, max(2.2, audio_duration - st - 1.5))
            if st + dur > audio_duration - 1.0:
                continue
            wpct = 52
            cw = 1080 * wpct / 100
            im = Image.open(card)
            ch = cw * (im.height / im.width)
            left = (k % 2 == 0)
            xc = ((IMG_BOX[0] + 14 + cw / 2) if left else (IMG_BOX[2] - 14 - cw / 2)) / 1080 * 100
            yc = (IMG_BOX[3] - 14 - ch / 2) / 1920 * 100
            out.append({"image": str(card), "start": st, "dur": dur, "x": xc, "y": yc, "width": wpct, "rotate": -3 if left else 3,
                        "effect": "슬라이드왼쪽" if left else "슬라이드오른쪽", "radius": 14, "shadow": True, "border": "#FFFFFF", "bw": 4})
            print(f"핵심 사진 {k + 1}/{n} 얹기: {st:.1f}초부터 {dur:.1f}초")
        return out
    except Exception as e:
        print(f"  핵심 사진 건너뜀 ({type(e).__name__}: {e})")
        return []


def build_one(idx, item):
    country = safe_country(item)

    print(f"\n[{idx}] {country}")

    # 제목 점검 (대본 검증 -> 제목 -> 영상 순서): 제목 끝이 잘렸거나 제목의 큰 숫자가 최종 대본에 없으면 영상 전에 바로잡는다
    try:
        import generate_script as _G
        if not _G.title_consistent(item):
            for _k in ("title_line1", "title_line2"):
                _l = item.get(_k) or ""
                if _G.title_truncated(_l):
                    item[_k] = _l.rsplit(" ", 1)[0].rstrip(",·") ; print(f"  [제목 보정] {_k} 끝이 잘려 있어 마지막 조각을 뺐습니다 -> {item[_k]}")
            if not _G.title_consistent(item):
                print("  [제목 경고] 제목의 숫자가 대본과 맞지 않습니다 (보통 generate_script --extras-only 단계에서 먼저 새로 쓰므로 여기까지 오지 않습니다).")
    except Exception as _e:
        print(f"  (제목 점검 건너뜀: {type(_e).__name__}: {_e})")

    audio_path = get_audio_path(item, idx)
    if not audio_path:
        raise FileNotFoundError(f"오디오 파일을 찾지 못했습니다: {idx:04d}")

    timing_path = get_timing_path(item, idx)
    visual_paths = get_visual_paths(idx, item)

    print(f"오디오: {audio_path}")
    print(f"타이밍: {timing_path}")
    srcs, real_images = load_scene_sources(
        visual_paths, country, str(item.get("topic") or "")
    )
    print(f"이미지: {real_images}/{item_scene_count(item)}장 사용 (나머지는 대체 카드)")
    _used = used_scene_count(item)           # 대본 문장이 적어 안 쓰이는 뒤쪽 장면은 없어도 됨
    _miss = [n for n, p in enumerate(visual_paths[:_used], 1) if not p.exists()]
    if _miss and os.environ.get("ALLOW_PLACEHOLDER", "") != "1":
        raise RuntimeError(f"이미지 누락: 장면 {_miss or '읽기 실패'} -> 영상을 만들지 않습니다. 이미지 탭에서 '빠진 이미지 받기' 또는 사진 올리기 후 다시 하세요 "
                           "(색 카드로라도 만들려면 환경변수 ALLOW_PLACEHOLDER=1)")

    audio = AudioFileClip(str(audio_path))
    audio_duration = float(audio.duration)

    script = (
        item.get("script")
        or item.get("narration")
        or item.get("대본")
        or item.get("text")
        or ""
    )

    timings = load_timings(timing_path, audio_duration, script)

    # 장면(이미지)은 대본 문장 묶음에 맞춰 바뀐다 (그 문장을 읽는 동안 그 장면 이미지)
    starts = scene_starts(script, timings, audio_duration, item_scene_count(item), n_img=lead_images(visual_paths), sent_map=item.get("scene_map"), img_map=item.get("scene_img"))
    srcs = apply_scene_order(srcs, item, script)
    n_scenes = len(starts)
    srcs = srcs[:n_scenes]
    scene_duration = audio_duration / max(n_scenes, 1)

    print(f"오디오 길이: {audio_duration:.2f}초")
    print(f"모션: 줌 {ZOOM*100:.0f}% / 크로스페이드 {XFADE:.2f}초")

    for i in range(n_scenes):
        start = starts[i]
        end = audio_duration if i == n_scenes - 1 else starts[i + 1]
        print(f"  장면 {i+1}: {start:.2f}s ~ {end:.2f}s")

    _ends = list(starts[1:]) + [audio_duration]
    _stexts = [" ".join(str(t_["text"]) for t_ in timings if t_["start"] < _ends[k] - 0.05 and t_["end"] > starts[k] + 0.05) for k in range(len(starts))]
    scene_clips = [make_image_box_clip(srcs, audio_duration, starts=starts, scene_texts=_stexts)]

    # 편집 포인트(UI '편집 포인트' 탭): 지정한 문장이 읽히는 동안 지정한 이미지를 크게 보여주거나 여러 이미지를 번갈아(교차 편집) 보여줌
    try:
        import edit_points as EP
        # 지시 글만 저장돼 있으면 여기서 해석하고, 받지 않은 이미지는 자동으로 받는다 (렌더링 때 그때그때 반영)
        if str(item.get("edit_points_text") or "").strip() and not item.get("edit_points"):
            try:
                item["edit_points"] = EP.parse_text(split_sentences(script), item["edit_points_text"])
                print(f"  편집 지시 해석: {len(item['edit_points'])}개")
            except BaseException as e:
                print(f"  편집 지시 해석 실패: {e}")
        if item.get("edit_points"):
            _fd = Path(visual_paths[0]).parent
            if any(not EP.image_path(_fd, k_, j_).exists() for k_, p_ in enumerate(item["edit_points"], 1) for j_ in range(len(p_.get("queries") or []))):
                print("  편집 포인트 이미지 받는 중...")
                try:
                    EP.fetch_points(idx, item)
                except BaseException as e:
                    print(f"  편집 포인트 이미지 받기 실패: {e}")
        for t0, t1, act, js, iv, k in EP.resolve(item.get("edit_points"), timings, audio_duration):
            folder_ = Path(visual_paths[0]).parent
            eimgs = []
            for j in js:
                ep_ = EP.image_path(folder_, k, j)
                if ep_.exists():
                    eimgs.append(Image.fromarray(prepare_scene_image(ep_)))
            if not eimgs:
                print(f"  편집 포인트 {k}: 이미지가 없어 건너뜀 (편집 포인트 탭에서 이미지 받기)")
                continue
            dur_ = t1 - t0

            def _ef(t, eimgs=eimgs, act=act, iv=iv, dur_=dur_, k=k):
                if act == "cross" and len(eimgs) > 1:
                    j = int(t / iv) % len(eimgs)
                    return np.asarray(render_motion_frame(eimgs[j], j + k, min((t % iv) / iv, 1.0), ZOOM), dtype=np.uint8)
                if act == "sequence" and len(eimgs) > 1:  # 순서대로 한 번씩 (마지막 이미지는 구간 끝까지 유지)
                    seg = dur_ / len(eimgs)
                    j = min(int(t / seg), len(eimgs) - 1)
                    return np.asarray(render_motion_frame(eimgs[j], j + k, min((t - j * seg) / seg, 1.0), ZOOM), dtype=np.uint8)
                return np.asarray(render_motion_frame(eimgs[0], k, min(t / max(dur_, 0.01), 1.0), ZOOM), dtype=np.uint8)

            scene_clips.append(VideoClip(_ef, duration=dur_).set_start(t0).set_position((IMG_BOX[0], IMG_BOX[1])))
            print(f"  편집 포인트 {k}: {t0:.1f}s~{t1:.1f}s {act} ({len(eimgs)}장)")
    except Exception as e:
        print(f"  편집 포인트 적용 실패: {type(e).__name__}: {e}")

    # 움직이는 인포그래픽 장면(item["anim"]): 정한 문장 구간 동안 이미지 영역을 숫자·타임라인·지도 이동선으로 채운다
    try:
        import anim_info as AI
        _sents = split_sentences(script)
        _tot = sum(_nospace(x) for x in _sents) or 1
        for k_, sp_ in enumerate(item.get("anim") or [], 1):
            if sp_.get("on") is False:
                continue
            if not AI.verify(sp_, script):
                print(f"  움직이는 그래픽 {k_} 건너뜀: 현재 대본과 맞지 않는 숫자")
                continue
            s_ = min(max(1, int(sp_.get("s") or 1)), len(_sents))
            e_ = min(max(s_, int(sp_.get("e") or s_)), len(_sents))
            t0_ = time_at_fraction(sum(_nospace(x) for x in _sents[:s_ - 1]) / _tot, timings)
            t1_ = time_at_fraction(sum(_nospace(x) for x in _sents[:e_]) / _tot, timings)
            t1_ = min(max(t1_, t0_ + 2.5), audio_duration)
            d_ = t1_ - t0_

            def _af(t, sp_=sp_, d_=d_):
                return np.asarray(AI.frame(sp_, min(t / max(d_ * 0.85, 0.01), 1.0)), dtype=np.uint8)

            scene_clips.append(VideoClip(_af, duration=d_).set_start(t0_).set_position((IMG_BOX[0], IMG_BOX[1])))
            print(f"  움직이는 그래픽 {k_}: {sp_.get('kind')} {t0_:.1f}s~{t1_:.1f}s")
    except Exception as e:
        print(f"  움직이는 그래픽 적용 실패: {type(e).__name__}: {e}")

    # AI 모션 장면: 앞쪽 장면 N개(item["i2v"], 기본 환경변수 I2V_SCENES)를 무료 이미지→영상(Wan 2.2)으로 움직인다. 실패하면 정지 이미지 그대로
    try:
        _nm = int(item.get("i2v", os.environ.get("I2V_SCENES", "0")) or 0)
        if _nm > 0:
            import i2v_motion
            _fdir = Path(visual_paths[0]).parent
            from moviepy.editor import VideoFileClip, vfx
            _wt = str(item.get("wiki_title") or "").replace("_", " ")
            for k_ in range(min(_nm, n_scenes)):
                _len = _ends[k_] - starts[k_]
                _png = _fdir / f"motion_src_{k_+1:02d}.png"
                srcs[k_].convert("RGB").save(_png)
                _txt = _stexts[k_] if k_ < len(_stexts) else ""
                _pr = f"{_wt}, historical documentary footage, realistic, natural subtle motion, slow camera push in".strip(", ")
                _mp = i2v_motion.animate(_png, _pr, _len + 0.3, _fdir / f"motion_{k_+1:02d}.mp4")
                if not _mp:
                    continue
                _mc = VideoFileClip(str(_mp), audio=False)
                _mc = _mc.resize((IMG_BOX[2] - IMG_BOX[0], IMG_BOX[3] - IMG_BOX[1]))
                if _mc.duration < _len:
                    _mc = _mc.fx(vfx.freeze, t=max(_mc.duration - 0.05, 0), total_duration=_len)
                _mc = _mc.subclip(0, min(_mc.duration, _len)).set_start(starts[k_]).set_position((IMG_BOX[0], IMG_BOX[1]))
                scene_clips.append(_mc)
                print(f"  AI 모션 장면 {k_+1}: {starts[k_]:.1f}s~{_ends[k_]:.1f}s")
    except Exception as e:
        print(f"  AI 모션 적용 실패: {type(e).__name__}: {e}")

    # 스톡 영상 훅 (item["clip_query"], 영어): 첫 문장이 읽히는 동안 실제 촬영 영상을 이미지 박스에 깐다. 실패하면 그냥 이미지로 진행
    try:
        _cq = str(item.get("clip_query") or "").strip()
        if _cq:
            import clip_fetch
            from moviepy.editor import VideoFileClip
            _cp = Path(visual_paths[0]).parent / "clip_hook.mp4"
            if not _cp.exists():
                _cr = clip_fetch.fetch(_cq, _cp)
                print(f"  스톡 영상 받기: {'성공' if _cr else '없음'} ({_cq})")
            if _cp.exists():
                _bw, _bh = IMG_BOX[2] - IMG_BOX[0], IMG_BOX[3] - IMG_BOX[1]
                _vc = VideoFileClip(str(_cp), audio=False)
                _sents0 = split_sentences(script)
                _tot0 = sum(_nospace(x) for x in _sents0) or 1
                _t1 = time_at_fraction(_nospace(_sents0[0]) / _tot0, timings) if _sents0 else 4.0
                _dur = min(max(_t1, 3.0), 6.0, _vc.duration, audio_duration)
                _vc = _vc.subclip(0, _dur)
                _sc = max(_bw / _vc.w, _bh / _vc.h)
                _vc = _vc.resize(_sc)
                _vc = _vc.crop(x_center=_vc.w / 2, y_center=_vc.h / 2, width=_bw, height=_bh)
                scene_clips.append(_vc.set_start(0).set_position((IMG_BOX[0], IMG_BOX[1])))
                print(f"  스톡 영상 훅: 0~{_dur:.1f}s")
    except Exception as e:
        print(f"  스톡 영상 적용 실패: {type(e).__name__}: {e}")

    # 배경 템플릿(프로필/제목/크레딧/하단바) + 이미지 박스 + 모서리 오버레이
    title1, title2 = split_title(item)
    template = make_template(
        title1, title2,
        LAYOUT_CFG["credit"]
        or ((credit_label(item) or ("" if (os.environ.get("SCREEN_CREDIT", "1") == "0" or item.get("image_credits")) else "Photos: Pixabay")) if (item.get("image_source") in ("pixabay", "commons") and real_images) else country),
        None,
        channel_name=LAYOUT_CFG["channel"],
        handle=LAYOUT_CFG["handle"],
        avatar_path=LAYOUT_CFG["avatar"],
        title_opts=item.get("title_opts"),
    )
    bg_clip = ImageClip(np.array(template)).set_duration(audio_duration)
    corner = (
        ImageClip(np.array(make_corner_overlay()))
        .set_duration(audio_duration)
        .set_position((IMG_BOX[0], IMG_BOX[1]))
    )

    # script=영상에 대본 자막(기본) / srt=.srt 파일만(영상엔 자막 없음) / both=둘 다 / highlight=예전 핵심 문구
    caption_mode = subtitles.caption_mode()
    scrim_arr = make_scrim() if caption_mode == "highlight" else make_scrim(h=300, max_alpha=60)
    scrim = (
        ImageClip(scrim_arr)
        .set_duration(audio_duration)
        .set_position((IMG_BOX[0], IMG_BOX[3] - scrim_arr.shape[0]))
    )

    layers = [bg_clip] + scene_clips + ([] if caption_mode == "srt" else [scrim]) + [corner]
    base = CompositeVideoClip(layers, size=(W, H)).set_duration(audio_duration)

    _kp_ov = key_photo_overlay(idx, item, audio_duration)      # 실사 팝업이 있으면 자막을 맨 위로(실사 카드가 아래쪽에 뜨므로 안 가리게)
    global CAP_TOP
    CAP_TOP = bool(_kp_ov) and os.environ.get("CAP_TOP_ON_PHOTO", "1") != "0"
    caption_clips = []
    all_cues = subtitles.make_cues(timings, audio_duration)   # 대본 자막 조각 (SRT는 어떤 방식이든 같이 만든다)
    srt_text = subtitles.to_srt(all_cues)
    _rv = "word" if item.get("rap") else subtitles.reveal_style()      # 랩=단어 박기 / 일반=karaoke(기본)·word·type·off
    if item.get("rap"):                # 랩 소재: 단어가 나올 때마다 한 단어씩 박히는 자막 (SRT 는 위의 일반 문장 자막 그대로)
        all_cues = subtitles.make_cues(timings, audio_duration, reveal=True)
    elif _rv != "off":                 # 일반 소재: 단어 시각을 글자 수로 추정해 읽는 만큼 색이 물들거나(karaoke) 타자기처럼(type) 나타남
        try:
            all_cues = subtitles.make_cues(subtitles.estimate_words(timings), audio_duration, reveal=True, chars=(_rv == "type"))
            print(f"자막 효과: {_rv} ({len(all_cues)}조각)")
        except Exception as e:
            print(f"  자막 효과 건너뜀({type(e).__name__}: {e}) → 일반 자막")
            all_cues = subtitles.make_cues(timings, audio_duration)
    if caption_mode in ("highlight", "script_hl"):
        # 핵심 문구 (예전 방식). script_hl 이면 대본 자막과 겹치지 않게 이미지 위쪽에 표시
        cues = highlight_cues(item, timings, audio_duration, script)
        _st = hl_style(item, caption_mode)
        _rows = []
        for start, end, text in cues:
            print(f"  문구 {start:5.1f}s~{end:5.1f}s: {strip_marks(text)}")
            _rows.append({"text": text, "start": start, "dur": max(0.2, end - start), "effect": _st["effect"], "x": _st["x"], "y": _st["y"]})

        def _hl_render(o, reveal=None, _st=_st):
            im_ = make_highlight_image(o["text"], _st, crop=True)
            return im_, min(max(W * o["x"] / 100.0, im_.width / 2), W - im_.width / 2), min(max(H * o["y"] / 100.0, im_.height / 2), H - im_.height / 2), 1
        caption_clips.extend(overlays.make_clips(_rows, audio_duration, renderer=_hl_render))
    _hl_spans = [(c[0], c[1]) for c in cues] if caption_mode == "script_hl" else []      # 핵심 문구가 뜨는 구간: 그동안 자막 패널을 더 옅게(시선 분산↓)
    if caption_mode != "highlight":
        # 대본 자막: 음성 속도에 맞춰 2줄 이내 조각으로 나눠 보여주고, 사진 밝기에 따라 패널 진하기를 조절
        stats = [subtitles.region_stats(im) for im in srcs]
        cap_y = IMG_BOX[3] - subtitles.CAP_H - 18
        if os.environ.get("CAP_POS", "center") == "center":      # 기본: 화면(이미지 상자) 한가운데
            cap_y = int((IMG_BOX[1] + IMG_BOX[3]) / 2 - subtitles.CAP_H + 6 + 55)
        elif CAP_TOP:
            cap_y = IMG_BOX[1] - 12          # 패널은 상자 아래 기준 정렬: 2줄 패널의 윗선이 이미지 상단 안쪽에 오도록
        for start, end, text in (all_cues if subtitles.burn_in(caption_mode) else []):
            idxs = [k for k in range(n_scenes)
                    if starts[k] < end and (k == n_scenes - 1 or starts[k + 1] > start)] or [0]
            luma = max(stats[k][0] for k in idxs)
            std = max(stats[k][1] for k in idxs)
            print(f"  자막 {start:5.1f}s~{end:5.1f}s (밝기 {luma:3.0f}): {text}")
            _full = subtitles.FULL.get((round(start, 3), text))
            _dim = 0.55 if any(h0 < end and start < h1 for h0, h1 in _hl_spans) else 1.0
            _t = start
            if _full and item.get("rap") and os.environ.get("RAP_POP", "1") != "0" and end - start > 0.25:
                for _sc in (1.5, 1.25, 1.1):         # 단어가 나올 때 3프레임 동안 크게→작게 (팡!)
                    _d = min(1 / 24.0, end - _t)
                    caption_clips.append(ImageClip(subtitles.render_caption(text, luma, std, full=_full, pop=_sc, style=_rv, dim=_dim))
                                         .set_start(_t).set_duration(_d).set_position((IMG_BOX[0], cap_y)))
                    _t += _d
            cc = (
                ImageClip(subtitles.render_caption(text, luma, std, full=_full, style=_rv, dim=_dim))
                .set_start(_t)
                .set_duration(max(0.02, end - _t))
                .set_position((IMG_BOX[0], cap_y))
            )
            caption_clips.append(cc)

    # 직접 넣은 문구(overlays): UI '문구 넣기' 탭에서 입력한 시점/위치/효과대로 자막 위에 합성
    _ov_list = list(item.get("overlays") or [])
    if os.environ.get("END_CTA", "1") != "0" and not item.get("no_end_cta") and audio_duration > 12:
        _ov_list.append({"text": item.get("cta_text") or os.environ.get("END_CTA_TEXT") or "다음 사건이 궁금하다면 구독", "start": audio_duration - 3.2, "dur": 3.2,
                         "x": 50, "y": 81, "size": 66, "color": "#FFFFFF", "stroke": "#000000", "bold": True, "effect": "팝", "bg": "#E02020"})   # 끝 3초 화면 문구 구독 안내(구독자 0 대응 실험)
    overlay_clips = overlays.make_clips(_ov_list, audio_duration)
    _ig_ov = infographic_overlay(idx, item, script, timings, audio_duration)
    _img_clips = overlays.make_image_clips(list(item.get("image_overlays") or []) + ([_ig_ov] if _ig_ov else []) + list(_kp_ov or []), audio_duration)   # 이미지 얹기(+인포그래픽): 문구보다 아래층
    if _img_clips:
        print(f"이미지 얹기 {len(_img_clips)}개 적용")
    _shape_clips = overlays.make_shape_clips(item.get("shape_overlays"), audio_duration)   # 도형 강조(원·사각형·화살표)
    if _shape_clips:
        print(f"도형 강조 {len(item.get('shape_overlays') or [])}개 적용")
    overlay_clips = _img_clips + _shape_clips + overlay_clips
    if overlay_clips:
        print(f"문구 오버레이 {len(item.get('overlays') or [])}개 적용")

    final = CompositeVideoClip(
        [base] + caption_clips + overlay_clips,
        size=(W, H),
    ).set_duration(audio_duration)

    if os.environ.get("TV_FX", "").lower() in ("on", "1", "true"):
        final = tv_effect(final, audio_duration)          # 옛날 TV 켜짐/꺼짐 효과 (오디오는 그대로)
        print("TV 켜짐/꺼짐 효과 적용")

    try:
        import sfx
        mixed, sfx_events = sfx.mix(audio, starts, audio_duration)
        if sfx_events:
            print("효과음: " + ", ".join(f"{t:.1f}s {k}" for t, k in sfx_events))
        final = final.set_audio(mixed)
    except Exception as e:      # 효과음 때문에 영상 제작이 멈추면 안 됨
        print(f"효과음 건너뜀: {e}")
        final = final.set_audio(audio)

    VIDEO_DIR.mkdir(exist_ok=True)

    out_path = VIDEO_DIR / f"{idx:04d}_{safe_filename(country)}.mp4"
    if True:
        srt_path = out_path.with_suffix(".srt")
        srt_path.write_text(srt_text, encoding="utf-8")
        item["srt_path"] = str(srt_path)
        print(f"자막 파일(SRT): {srt_path}")

    print(f"렌더링 시작: {out_path}")

    final.write_videofile(
        str(out_path),
        fps=FPS,
        codec="libx264",
        audio_codec="aac",
        audio_fps=44100,
        preset="medium",
        threads=4,
        ffmpeg_params=[
            "-pix_fmt",
            "yuv420p",
        ],
    )

    try:
        import shorts_bgm
        if shorts_bgm.enabled(item):
            item["bgm_mood_used"] = shorts_bgm.apply(out_path, item)
    except Exception as _e:      # 배경음 때문에 영상 제작이 멈추면 안 됨
        print(f"  (배경음 건너뜀: {_e})")

    try:
        import loudness; loudness.normalize(out_path)      # 음량을 -14 LUFS 로 일정하게 (LOUDNORM=off 로 끔)
    except Exception as _e:
        print(f"  (음량 맞춤 건너뜀: {_e})")

    # DB 업데이트
    item["video_path_v6"] = str(out_path)
    item["status"] = "video_done"
    item["status_v6"] = "video_done"

    # 리소스 정리
    final.close()
    base.close()
    audio.close()
    for c in (scrim, corner, bg_clip):
        try:
            c.close()
        except Exception:
            pass

    for c in scene_clips:
        try:
            c.close()
        except Exception:
            pass

    for c in caption_clips + overlay_clips:
        try:
            c.close()
        except Exception:
            pass

    return out_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", type=int, default=None)
    parser.add_argument("--start", type=int, default=0,
                        help="이 번호 이후의 소재만 처리 (PC에서 이미 만든 옛 소재 건너뛰기)")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--channel", default=LAYOUT_CFG["channel"], help="채널명")
    parser.add_argument("--handle", default=LAYOUT_CFG["handle"], help="@핸들")
    parser.add_argument("--avatar", default="avatar.png", help="프로필 이미지 경로 (기본: avatar.png)")
    parser.add_argument("--credit", default="", help="이미지 아래 크레딧 (기본: country)")
    parser.add_argument("--zoom", type=float, default=None,
                        help="Ken Burns 최대 확대 비율 (기본 0.12 = 12%%, 0이면 정지)")
    parser.add_argument("--xfade", type=float, default=None,
                        help="장면 전환 크로스페이드 초 (기본 0.4, 0이면 하드컷)")
    args = parser.parse_args()
    global ZOOM, XFADE
    if args.zoom is not None:
        ZOOM = max(0.0, min(args.zoom, 0.3))
    if args.xfade is not None:
        XFADE = max(0.0, args.xfade)
    LAYOUT_CFG.update(channel=args.channel, handle=args.handle, avatar=args.avatar,
                      credit=args.credit)

    db = load_db()
    items = get_items(db)

    targets = []

    if args.index is not None:
        if args.index < 0 or args.index >= len(items):
            raise IndexError(f"index 범위 오류: {args.index}")
        targets = [(args.index, items[args.index])]
    else:
        from common import priority_order
        for idx in priority_order(items, range(len(items))):
            item = items[idx]
            if idx < args.start:
                continue
            if item.get("rap") or item.get("status") == "rejected":
                continue      # 랩 복제·폐기 소재는 일반 제작 대상이 아님 (랩은 rap_short 흐름에서 --index 로 만든다)
            if (
                item.get("status_tts_v2") == "done"
                and item.get("status_v6") != "video_done"
                and not item.get("video_path_v6")
                and get_audio_path(item, idx)  # 오디오가 실제로 있는 소재만
            ):
                targets.append((idx, item))

        if args.limit:
            _want = args.limit
            targets = targets[:_want + 5]      # 앞 소재가 실패해도(이미지 누락 등) 다음 소재로 넘어가 limit 개를 채운다

    if not targets:
        print("처리할 항목이 없습니다.")
        return

    success = 0

    _lim = args.limit if (args.index is None and args.limit) else None
    for idx, item in targets:
        if _lim and success >= _lim:
            break
        try:
            out = build_one(idx, item)
            save_db(db)
            print(f"성공: {idx} / {out}")
            item.pop("render_fail", None); item.pop("render_fail_why", None)
            success += 1
        except Exception as e:
            print(f"실패: {idx} / {type(e).__name__}: {e}")
            if "이미지 누락" not in str(e):       # 이미지 한도(429)로 못 만든 건 소재 잘못이 아니므로 폐기 횟수에 넣지 않는다
                item["render_fail"] = int(item.get("render_fail") or 0) + 1      # auto_resolve 가 3회 연속 실패하면 폐기해 자리를 비운다
            item["render_fail_why"] = f"{type(e).__name__}: {str(e)[:120]}"

    save_db(db)
    print(f"\n완료: {success} / {len(targets)}")


if __name__ == "__main__":
    main()
