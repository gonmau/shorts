# -*- coding: utf-8 -*-
"""대본 자막: 음성 속도에 맞춰 문장을 알맞은 길이로 나눠 보여준다.

- 글자 크기는 일정(너무 크지도 작지도 않게). 한 화면은 최대 2줄이라 잘리지 않는다. 긴 문장은 여러 장으로 나눈다.
- 각 조각이 나오는 시각은 TTS 문장 시간(start/end) 안에서 글자 수 비율로 정한다 (읽는 속도와 맞음).
- 배경 사진의 밝기/복잡도를 보고 글자 뒤 반투명 패널의 진하기를 조절한다 (흰 글자 + 검은 테두리 + 패널).
"""
import os
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import textfix  # noqa: F401  (글꼴에 없는 하이픈 등을 네모칸 대신 안전한 글자로)

BOX_W = 1000            # 이미지 박스 폭
FONT_SIZE = int(os.environ.get("SUB_FONT_SIZE") or 68)      # 핸드폰·중장년 시청층을 위해 58 → 68 (환경변수 SUB_FONT_SIZE 로 조절)
MAX_LINES = 2
CHUNK_LINES = max(1, min(2, int(os.environ.get("SUB_LINES") or 1)))   # 한 번에 보이는 자막은 기본 1줄(읽는 부담↓). SUB_LINES=2 로 예전 방식
PAD_X, PAD_Y = 38, 22   # 패널 안쪽 여백
MAX_TEXT_W = BOX_W - 2 * 64
LINE_GAP = 8
MIN_SHOW = 0.85         # 한 조각 최소 표시 시간(초)
_FONT_CACHE = {}


HILITE = (255, 214, 10, 255) if os.environ.get("SUB_YELLOW") == "1" else (255, 255, 255, 255)   # 기본: 노란 강조 없음(흰색)


def _font(size=FONT_SIZE):
    import fonts as _F
    _rp = _F.role_path("sub")
    key = (size, _rp)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    cands = ([_rp] if _rp else []) + [
        r"C:\Windows\Fonts\malgunbd.ttf", r"C:\Windows\Fonts\NanumGothicBold.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    ]
    f = None
    for p in cands:
        if os.path.exists(p):
            f = ImageFont.truetype(p, size)
            break
    _FONT_CACHE[key] = f or ImageFont.load_default()
    return _FONT_CACHE[key]


_DRAW = ImageDraw.Draw(Image.new("RGB", (4, 4)))
_asc, _desc = _font().getmetrics()
CAP_H = MAX_LINES * (_asc + _desc + LINE_GAP) + 2 * PAD_Y + 14   # 2줄 패널이 잘리지 않는 높이


def _w(text, font=None):
    return _DRAW.textlength(text, font=font or _font())


def wrap(text, max_w=MAX_TEXT_W, font=None):
    """공백 단위로 줄바꿈. 한 단어가 한 줄보다 길면 글자 단위로 자른다."""
    font = font or _font()
    lines, cur = [], ""
    for word in str(text).split():
        pieces = [word]
        if _w(word, font) > max_w:
            pieces, buf = [], ""
            for ch in word:
                if _w(buf + ch, font) > max_w and buf:
                    pieces.append(buf)
                    buf = ch
                else:
                    buf += ch
            pieces.append(buf)
        for pc in pieces:
            trial = pc if not cur else cur + " " + pc
            if cur and _w(trial, font) > max_w:
                lines.append(cur)
                cur = pc
            else:
                cur = trial
    if cur:
        lines.append(cur)
    return lines


def _nospace(t):
    return len(re.sub(r"\s+", "", str(t)))


def split_chunks(sentence, max_lines=None):
    """문장을 (최대 max_lines줄에 들어가는) 자막 조각으로 나눈다. 쉼표 등 끊어 읽는 곳을 우선한다."""
    max_lines = max_lines or CHUNK_LINES
    words = str(sentence).split()
    chunks, cur = [], []
    for w in words:
        trial = cur + [w]
        if cur and len(wrap(" ".join(trial))) > max_lines and re.search(r"\d", cur[-1]) and re.match(r"^(명|년|개|원|일|월|위|배|번|곳|km|㎞|%|만|천|억|시간|달러|세)", w) and len(cur) > 1:
            chunks.append(cur[:-1]); cur = [cur[-1], w]         # '19만 / 명이' 처럼 숫자와 단위가 갈라지지 않게 숫자 단어째 다음 조각으로
        elif cur and len(wrap(" ".join(trial))) > max_lines:
            chunks.append(cur)
            cur = [w]
        elif cur and re.search(r"[,，、;:]$", cur[-1]) and _nospace(" ".join(cur)) >= 12:
            chunks.append(cur)   # 쉼표에서 끊어도 앞 조각이 너무 짧지 않으면 거기서 나눈다
            cur = [w]
        else:
            cur = trial
    if cur:
        chunks.append(cur)
    # 마지막 조각이 너무 짧으면(외톨이) 앞 조각의 끝 단어를 가져와 균형을 맞춘다
    while len(chunks) >= 2 and _nospace(" ".join(chunks[-1])) < 9 and len(chunks[-2]) > 1:
        moved = chunks[-2][-1]
        if len(chunks[-2]) > 1 and re.search(r"\d", chunks[-2][-2]) and re.match(r"^(명|년|개|원|일|월|위|배|번|곳|km|㎞|%|만|천|억|시간|달러|세)", moved):
            moved = None
        if moved is None:
            if _nospace(" ".join(chunks[-2][:-2])) < 9 or len(chunks[-2]) < 3: break
            moved2 = chunks[-2][-2:]
            if len(wrap(" ".join(moved2 + chunks[-1]))) > max_lines: break
            chunks[-2] = chunks[-2][:-2]; chunks[-1] = moved2 + chunks[-1]; continue
        if _nospace(" ".join(chunks[-2][:-1])) < 9 or len(wrap(" ".join([moved] + chunks[-1]))) > max_lines:
            break
        chunks[-2] = chunks[-2][:-1]
        chunks[-1] = [moved] + chunks[-1]
    out = [" ".join(c) for c in chunks]
    if len(out) >= 2 and _nospace(out[-1]) < 6 and len(wrap(out[-2] + " " + out[-1])) <= max_lines:
        out[-2:] = [out[-2] + " " + out[-1]]
    return out


FULL = {}      # (시작시각, 부분 텍스트) -> 전체 줄 텍스트. 랩 자막 '한 단어씩 박기' 때 자리를 고정하려고 쓴다


def reveal_style():
    """일반(비랩) 영상의 자막 효과. CAPTION_REVEAL: karaoke(기본: 줄 전체를 보여주고 읽은 부분이 노랗게 물듦, 무음 시청자도 미리 읽을 수 있음) /
    word(랩처럼 단어가 나올 때마다 한 단어씩 쌓임) / type(타자기: 음절 단위로 한 글자씩) / off(예전 방식: 조각 통째로)"""
    import os
    m = (os.environ.get("CAPTION_REVEAL") or "type").strip().lower()
    return m if m in ("karaoke", "word", "type", "off") else "type"


def estimate_words(timings):
    """단어별 시작 시각이 없는 문장(일반 TTS)에 글자 수 비례로 단어 시작 시각을 추정해 넣는다. 쉼표·마침표 뒤에는 짧은 쉼을 더한다."""
    out = []
    for t in timings:
        t = dict(t)
        toks = str(t.get("text", "")).split()
        if toks and not t.get("words"):
            st, en = float(t["start"]), float(t["end"])
            w = []
            for k, tok in enumerate(toks):
                n = max(1.0, sum(2.0 if ch.isdigit() else 1.0 for ch in tok if not re.match(r"[.,!?…~\-—·'\"“”‘’()]", ch)))
                pause = 1.6 if (re.search(r"[,，]$", tok) and k + 1 < len(toks)) else (2.4 if re.search(r"[.!?]$", tok) and k + 1 < len(toks) else 0.0)
                w.append((n, pause))
            tot = sum(n + p for n, p in w) or 1.0
            acc, ws = 0.0, []
            for n, p in w:
                ws.append({"start": st + (en - st) * acc / tot})
                acc += n + p
            t["words"] = ws
        out.append(t)
    return out


def make_cues(timings, audio_duration, reveal=False, chars=False):
    """[(시작, 끝, 텍스트)]. timings = [{start,end,text}] (TTS 문장 시간).
    reveal=True 이고 문장에 words(단어별 시작 시각)가 있으면 단어가 나올 때마다 한 단어씩 늘어나는 조각으로 만든다(랩 자막, 일반 영상의 karaoke/word).
    chars=True 면 단어 안을 글자(음절) 단위로 쪼개 타자기처럼 한 글자씩 늘어나게 한다. 2줄을 넘는 긴 문장은 자막 조각 단위로 나눠 같은 방식으로 처리한다."""
    cues = []
    for t in timings:
        st, en = float(t["start"]), float(t["end"])
        if en <= st or not str(t["text"]).strip():
            continue
        ws = t.get("words") or []
        toks = str(t["text"]).split()
        if reveal and ws and len(toks) == len(ws):
            if len(wrap(t["text"])) <= CHUNK_LINES:
                parts = [toks]
            else:
                parts = split_chunks(t["text"])
                parts = [p.split() if isinstance(p, str) else list(p) for p in parts]
            if sum(len(p) for p in parts) == len(toks) and [x for p in parts for x in p] == toks:
                base = 0
                for p in parts:
                    full = " ".join(p)
                    for k in range(len(p)):
                        g = base + k
                        a = float(ws[g]["start"]); b = float(ws[g + 1]["start"]) if g + 1 < len(ws) else en
                        last_part = base + len(p) == len(toks)
                        if chars:
                            word = p[k]; pre = " ".join(p[:k]) + (" " if k else "")
                            m = len(word); step = (b - a) / max(1, m)
                            # 너무 짧은 조각을 피하려고 0.12초 이상이 되도록 글자를 묶는다
                            grp = max(1, int(0.12 / step + 0.999)) if step > 0 else m
                            idx = list(range(grp, m, grp)) + [m]
                            prev = 0
                            for j in idx:
                                ca = a + step * prev; cb = a + step * j
                                cues.append([ca, cb, pre + word[:j], st, en, "R", full, bool(last_part and k + 1 == len(p) and j == m)])
                                prev = j
                        else:
                            cues.append([a, b, " ".join(p[:k + 1]), st, en, "R", full, bool(last_part and k + 1 == len(p))])
                    base += len(p)
                continue
        chunks = split_chunks(t["text"])
        weights = [max(1, _nospace(c)) for c in chunks]
        total, acc = float(sum(weights)), 0.0
        for c, wt in zip(chunks, weights):
            a = st + (en - st) * acc / total
            acc += wt
            b = st + (en - st) * acc / total
            cues.append([a, b, c, st, en])
    # 너무 짧게 지나가는 조각은 같은 문장의 다음 조각과 합친다 (합쳐도 2줄 이하일 때)
    merged = []
    i = 0
    while i < len(cues):
        c = cues[i]
        while (len(c) == 5 and c[1] - c[0] < MIN_SHOW and i + 1 < len(cues) and len(cues[i + 1]) == 5 and cues[i + 1][3] == c[3]
               and len(wrap(c[2] + " " + cues[i + 1][2])) <= MAX_LINES):
            n = cues[i + 1]
            c = [c[0], n[1], c[2] + " " + n[2], c[3], c[4]]
            i += 1
        merged.append(c)
        i += 1
    # 끝 시각: 다음 조각 시작까지 이어 붙이되, 긴 침묵 뒤에는 잠깐만 남긴다. 최소 표시 시간 보장
    out = []
    for k, c in enumerate(merged):
        nxt = merged[k + 1][0] if k + 1 < len(merged) else audio_duration
        end = c[1]
        if len(c) > 5 and not c[7]:                       # 랩 자막의 중간 단어: 다음 단어가 나올 때까지 그대로
            end = min(end, audio_duration)
            if end > c[0]:
                out.append((c[0], end, c[2])); FULL[(round(c[0], 3), c[2])] = c[6]
            continue
        end = nxt if nxt - end < 0.6 else min(nxt, end + 0.4)
        if len(c) == 5: end = max(end, min(c[0] + MIN_SHOW, nxt))
        end = min(end, audio_duration)
        if end > c[0]:
            out.append((c[0], end, c[2]))
            if len(c) > 5: FULL[(round(c[0], 3), c[2])] = c[6]
    return out


def region_stats(img, box_h=CAP_H + 40):
    """자막이 놓이는 사진 아래쪽의 평균 밝기(0~255)와 복잡도(표준편차)."""
    if img is None:
        return 90.0, 30.0
    im = img.convert("L")
    w, h = im.size
    crop = im.crop((0, max(0, h - box_h), w, h)).resize((64, 16))
    a = np.asarray(crop, dtype=np.float32)
    return float(a.mean()), float(a.std())


def panel_alpha(luma, std):
    """사진이 밝거나 복잡할수록 패널을 진하게 (0.5 ~ 0.86)."""
    a = 0.50 + 0.28 * (luma / 255.0) + 0.14 * min(1.0, std / 70.0)
    k = float(os.environ.get("SUB_PANEL") or 0.65)      # 패널 진하기 배율(1=예전). 글자 테두리가 있어 옅어도 읽힘
    return max(0.5, min(0.86, a)) * k


def render_caption(text, luma=90.0, std=30.0, full=None, pop=1.0, style="word", dim=1.0):
    """BOX_W x CAP_H RGBA 배열. 패널은 아래쪽 기준으로 놓여 1줄/2줄 모두 바닥선이 같다.
    full 이 있으면(랩 자막) 전체 줄의 자리를 기준으로 패널/줄바꿈을 잡고 text(앞부분)의 단어만 보여준다. 가장 나중에 나온 단어는 노란색."""
    font = _font()
    lines = wrap(full or text)[:MAX_LINES] or [""]
    asc, desc = font.getmetrics()
    lh = asc + desc + LINE_GAP
    tw = max(_w(l, font) for l in lines)
    pw = int(min(BOX_W - 8, tw + 2 * PAD_X))
    ph = int(lh * len(lines) + 2 * PAD_Y - LINE_GAP)
    scale = 3
    panel = Image.new("L", (pw * scale, ph * scale), 0)
    ImageDraw.Draw(panel).rounded_rectangle((0, 0, pw * scale - 1, ph * scale - 1), radius=26 * scale, fill=255)
    panel = panel.resize((pw, ph), Image.Resampling.LANCZOS)
    img = Image.new("RGBA", (BOX_W, CAP_H), (0, 0, 0, 0))
    x0, y0 = (BOX_W - pw) // 2, CAP_H - ph - 6
    alpha = int(255 * panel_alpha(luma, std) * dim)
    shade = Image.new("RGBA", (pw, ph), (10, 10, 14, 255))
    shade.putalpha(panel.point(lambda v: v * alpha // 255))
    img.alpha_composite(shade, (x0, y0))
    d = ImageDraw.Draw(img)
    y = y0 + PAD_Y
    if full and style == "type":          # 타자기: 읽은 글자까지만 보이고 마지막 글자는 노랑
        shown = len(str(text).replace(" ", "")); n = 0
        for l in lines:
            x = (BOX_W - _w(l, font)) / 2
            for ch in l:
                if ch != " ":
                    n += 1
                    if n <= shown:
                        d.text((x, y), ch, font=font, fill=HILITE if n == shown else (255, 255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
                x += _w(ch, font)
            y += lh
        return np.asarray(img, dtype=np.uint8).copy()
    if full and style == "karaoke":       # 줄 전체를 보여주고(무음 시청자가 미리 읽도록) 읽은 단어까지 노랗게
        shown = len(str(text).split()); n = 0
        for l in lines:
            x = (BOX_W - _w(l, font)) / 2
            for wd in l.split():
                n += 1
                d.text((x, y), wd, font=font, fill=HILITE if n <= shown else (255, 255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
                x += _w(wd + " ", font)
            y += lh
        return np.asarray(img, dtype=np.uint8).copy()
    if full:
        shown = len(str(text).split()); n = 0
        pop_item = None
        for l in lines:
            x = (BOX_W - _w(l, font)) / 2
            for wd in l.split():
                n += 1
                if n <= shown:
                    if n == shown and pop > 1.001:       # 방금 나온 단어: 크게 튀었다가 제자리로 (팡!)
                        pop_item = (x, y, wd)
                    else:
                        d.text((x, y), wd, font=font, fill=HILITE if n == shown else (255, 255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
                x += _w(wd + " ", font)
            y += lh
        if pop_item:
            px, py, wd = pop_item
            ww = int(_w(wd, font)) + 24; hh = int(lh) + 24
            lay = Image.new("RGBA", (ww, hh), (0, 0, 0, 0))
            ImageDraw.Draw(lay).text((12, 12), wd, font=font, fill=HILITE, stroke_width=4, stroke_fill=(0, 0, 0, 255))
            nw, nh = int(ww * pop), int(hh * pop)
            lay = lay.resize((nw, nh), Image.Resampling.BICUBIC)
            cx, cy = px - 12 + ww / 2, py - 12 + hh / 2
            img.alpha_composite(lay, (max(0, int(px - 12)), max(0, int(cy - nh / 2))))   # 왼쪽 끝 기준: 앞 단어를 가리지 않고 오른쪽(빈 자리)으로 커짐
        return np.asarray(img, dtype=np.uint8).copy()
    for l in lines:
        x = (BOX_W - _w(l, font)) / 2
        d.text((x, y), l, font=font, fill=(255, 255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0, 255))
        y += lh
    return np.asarray(img, dtype=np.uint8).copy()


# ------------------------------------------------------------------ SRT / 자막 모드
def caption_mode():
    """CAPTION_MODE: script(영상에 자막 입힘, 기본) / srt(.srt 파일만, 영상엔 자막 없음) / both(둘 다) / highlight(예전 핵심 문구) / script_hl(대본 자막 + 핵심 문구 둘 다: 핵심 문구는 이미지 위쪽)"""
    import os
    m = (os.environ.get("CAPTION_MODE") or "script").strip().lower()
    return m if m in ("script", "srt", "both", "highlight", "script_hl") else "script"


def burn_in(mode):
    return mode in ("script", "both", "script_hl")


def _srt_time(t):
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(cues, offset=0.0, start_no=1):
    """[(시작, 끝, 텍스트)] -> SRT 문자열 (자막은 최대 2줄)."""
    out = []
    for n, (a, b, text) in enumerate(cues, start=start_no):
        lines = wrap(text)[:MAX_LINES] or [str(text)]
        out.append(f"{n}\n{_srt_time(a + offset)} --> {_srt_time(b + offset)}\n" + "\n".join(lines) + "\n")
    return "\n".join(out)
