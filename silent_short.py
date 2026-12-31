# -*- coding: utf-8 -*-
"""음성 없는 자막 전용 쇼츠(실험). TTS 없이 짧은 문구 + 인포그래픽 + 장면별 합성 현장음(저작권 무관).
사용: python silent_short.py [out.mp4]   (스펙은 SPEC 에서 수정)"""
import sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from moviepy.editor import VideoClip, AudioFileClip
import layout, subtitles
from layout import IMG_BOX, W, H, _font

FPS, SR = 30, 44100
BW, BH = IMG_BOX[2] - IMG_BOX[0], IMG_BOX[3] - IMG_BOX[1]
rng = np.random.default_rng(3)

# ---------------- 합성 현장음 ----------------
def _bp(x, lo, hi):
    f = np.fft.rfft(x); fr = np.fft.rfftfreq(len(x), 1 / SR)
    f[(fr < lo) | (fr > hi)] = 0
    y = np.fft.irfft(f, len(x)); return y / (np.abs(y).max() or 1)

def _lfo(n, hz, depth=0.3, seed=0):
    t = np.arange(n) / SR
    return 1 - depth + depth * np.sin(2 * np.pi * hz * t + seed)

def crowd(d, vol=0.5):
    n = int(d * SR); y = _bp(rng.standard_normal(n), 200, 1800) * _lfo(n, 0.35, 0.3)
    return y * vol

def _hit(n_total, at, f=520, amp=0.9):
    out = np.zeros(n_total); L = int(0.09 * SR)
    t = np.arange(L) / SR
    h = (np.sin(2 * np.pi * f * t) * np.exp(-t * 55) + 0.5 * rng.standard_normal(L) * np.exp(-t * 90)) * amp
    a = int(at * SR)
    if a + L < n_total: out[a:a + L] += h
    return out

def rally(d, vol=0.5):
    n = int(d * SR); y = crowd(d, 0.25); t = 0.3
    while t < d - 0.2:
        y += _hit(n, t, f=rng.uniform(420, 620)) * 0.5
        t += rng.uniform(0.7, 1.1)
    return y

def clock(d, vol=0.5):
    n = int(d * SR); y = np.zeros(n); t = 0.0
    while t < d - 0.1:
        L = int(0.03 * SR); tt = np.arange(L) / SR
        y[int(t * SR):int(t * SR) + L] += np.sin(2 * np.pi * 1800 * tt) * np.exp(-tt * 180) * 0.7
        t += 0.5
    return y * vol + _bp(rng.standard_normal(n), 60, 140) * 0.25 * _lfo(n, 0.2, 0.4)

def drone(d, vol=0.5, f=55):
    n = int(d * SR); t = np.arange(n) / SR
    y = (np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 1.5 * t) + 0.3 * np.sin(2 * np.pi * f * 2 * t)) * _lfo(n, 0.15, 0.4)
    return y / 1.8 * vol + crowd(d, 0.12)

def applause(d, vol=0.5):
    n = int(d * SR); y = np.zeros(n)
    for _ in range(int(d * 90)):
        a = rng.integers(0, n - 800); L = 600
        y[a:a + L] += rng.standard_normal(L) * np.exp(-np.arange(L) / 120) * rng.uniform(0.2, 1)
    env = np.minimum(1, np.arange(n) / (0.5 * SR))
    return _bp(y, 500, 6000) * env * vol * 1.2 + crowd(d, 0.2)

AMB = dict(crowd=crowd, rally=rally, clock=clock, drone=drone, applause=applause)

# ---------------- 인포그래픽 카드 (1000x1000) ----------------
NAVY, GOLD, PUR = (14, 30, 60), (255, 214, 10), (92, 36, 130)
def _c(d, text, y, size, fill, bold=True):
    f = _font(size, bold); w = d.textlength(text, font=f); d.text(((BW - w) / 2, y), text, font=f, fill=fill)

def card_vs(p):
    im = Image.new("RGB", (BW, BH), NAVY); d = ImageDraw.Draw(im)
    _c(d, "2010 · 윔블던 · 18번 코트", 40, 44, (170, 190, 230))
    _c(d, "존 이스너", 120, 104, (255, 255, 255)); _c(d, "미국 · 키 208cm", 245, 42, (170, 190, 230))
    _c(d, "VS", 320, 90, GOLD)
    _c(d, "니콜라 마위", 620, 104, (255, 255, 255)); _c(d, "프랑스", 745, 42, (170, 190, 230))
    return im

def card_score(p):
    im = Image.new("RGB", (BW, BH), NAVY); d = ImageDraw.Draw(im)
    _c(d, "세트 스코어", 30, 48, (170, 190, 230))
    for i, s in enumerate(["6-4", "3-6", "6-7", "7-6"]):
        if p > i * 0.12:
            _c(d, f"{i+1}세트   {s}", 80 + i * 72, 58, (255, 255, 255))
    if p > 0.55:
        _c(d, "5세트", 600, 50, (170, 190, 230))
        k = min(1, (p - 0.55) / 0.35)
        _c(d, f"{int(70*k)} - {int(68*k)}", 680, 170, GOLD)
    return im

def card_counter(p):
    im = Image.new("RGB", (BW, BH), PUR); d = ImageDraw.Draw(im)
    _c(d, "총 경기 시간", 50, 50, (230, 210, 245))
    k = min(1, p / 0.7); tot = int(665 * k)
    _c(d, f"{tot // 60:02d}:{tot % 60:02d}", 140, 230, (255, 255, 255))
    if p > 0.6:
        _c(d, "183게임", 610, 120, GOLD); _c(d, "한 경기 역대 최다", 770, 52, (255, 255, 255))
    return im

# ---------------- 구성 ----------------
M = "my_images/1119_%s.jpg"
SPEC = [  # (길이, 시각, 자막, 현장음)
    (4.0, ("img", M % "02", 1.0, 1.12), "2010년 윔블던 1회전", "crowd"),
    (4.0, ("card", card_vs), "이스너 vs 마위", "crowd"),
    (5.0, ("img", M % "14", 1.1, 1.0), "4세트 뒤 어둠에 중단", "rally"),
    (5.5, ("card", card_score), "5세트는 타이브레이크가 없다", "drone"),
    (4.5, ("img", M % "13", 1.0, 1.12), "경기는 3일째로", "clock"),
    (5.5, ("card", card_counter), "11시간 5분", "clock"),
    (4.5, ("img", M % "11", 1.12, 1.0), "70-68 이스너 승", "applause"),
]
CAP_CENTER_Y = int((IMG_BOX[1] + IMG_BOX[3]) / 2 - subtitles.CAP_H + 6 + 55)

def _img(path):
    return ImageOps.fit(Image.open(path).convert("RGB"), (int(BW * 1.15), int(BH * 1.15)), Image.LANCZOS)

def build(out):
    tpl = np.asarray(layout.make_template("11시간 5분짜리", "1회전 한 경기", ""))
    ov = layout.make_corner_overlay(); ova = np.asarray(ov)
    segs, t0 = [], 0.0
    for dur, vis, cap, amb in SPEC:
        segs.append((t0, t0 + dur, vis, cap, amb)); t0 += dur
    total = t0
    imgs = {s[2][1]: _img(s[2][1]) for s in segs if s[2][0] == "img"}
    capcache = {}
    chars = lambda s: len(s.replace(" ", ""))

    def frame(t):
        seg = next((s for s in segs if s[0] <= t < s[1]), segs[-1]); a, b, vis, cap, _ = seg; p = (t - a) / (b - a)
        base = tpl.copy()
        if vis[0] == "img":
            big = imgs[vis[1]]; z = vis[2] + (vis[3] - vis[2]) * p
            cw, ch = int(big.width / z * 1.0 / 1.15 * 1.15 / 1.15 * 1.0), 0
            cw = int(big.width / z); ch = int(BH * cw / BW)
            x = (big.width - cw) // 2; y = (big.height - ch) // 2
            box = np.asarray(big.crop((x, y, x + cw, y + ch)).resize((BW, BH), Image.BILINEAR))
        else:
            box = np.asarray(vis[1](min(1.0, p / 0.85)))
        r = box.astype(np.float32); al = ova[..., 3:4].astype(np.float32) / 255
        r = r * (1 - al) + ova[..., :3] * al
        base[IMG_BOX[1]:IMG_BOX[3], IMG_BOX[0]:IMG_BOX[2]] = r.astype(np.uint8)
        # 자막: 음절 단위 (앞 70% 동안 타이핑, 나머지는 유지)
        n = chars(cap); shown = max(1, min(n, int(np.ceil(min(1.0, p / 0.55) * n))))
        if t - a < 0.15: shown = 0
        if shown:
            k = (cap, shown)
            if k not in capcache:
                txt, c = "", 0
                for chh in cap:
                    if chh != " ": c += 1
                    if c <= shown: txt += chh
                capcache[k] = subtitles.render_caption(txt, 100, 30, full=cap, style="type")
            cp = capcache[k]; al2 = cp[..., 3:4].astype(np.float32) / 255
            reg = base[CAP_CENTER_Y:CAP_CENTER_Y + subtitles.CAP_H, IMG_BOX[0]:IMG_BOX[0] + cp.shape[1]].astype(np.float32)
            base[CAP_CENTER_Y:CAP_CENTER_Y + subtitles.CAP_H, IMG_BOX[0]:IMG_BOX[0] + cp.shape[1]] = (reg * (1 - al2) + cp[..., :3] * al2).astype(np.uint8)
        return base

    # 오디오: 장면별 현장음 + 0.7초 크로스페이드
    n = int(total * SR); au = np.zeros(n); X = int(0.7 * SR)
    for a, b, _, _, amb in segs:
        d = (b - a) + 1.4; y = AMB[amb](d, 0.5)
        y[:X] *= np.linspace(0, 1, X); y[-X:] *= np.linspace(1, 0, X)
        s = int((a - 0.7) * SR)
        lo = max(0, s); au[lo:min(n, s + len(y))] += y[lo - s: lo - s + min(n, s + len(y)) - lo]
    au = au / (np.abs(au).max() or 1) * 0.8
    au[:int(0.3 * SR)] *= np.linspace(0, 1, int(0.3 * SR)); au[-int(1.0 * SR):] *= np.linspace(1, 0, int(1.0 * SR))
    wav = "/tmp/silent_amb.wav"
    with wave.open(wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((au * 32767).astype(np.int16).tobytes())
    clip = VideoClip(frame, duration=total).set_audio(AudioFileClip(wav))
    clip.write_videofile(out, fps=FPS, codec="libx264", audio_codec="aac", preset="medium", bitrate="6000k", logger=None)
    return out

if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else "/tmp/out/silent_1119.mp4"))
