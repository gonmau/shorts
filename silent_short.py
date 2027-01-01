# -*- coding: utf-8 -*-
"""음성 없는 자막 전용 쇼츠(실험). TTS 없이 짧은 문구 + 인포그래픽 + 장면별 합성 현장음(저작권 무관).
사용: python silent_short.py [out.mp4]   (스펙은 SPEC 에서 수정)"""
import os, sys, wave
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

def wind(d, vol=0.5):
    n = int(d * SR); return _bp(rng.standard_normal(n), 80, 700) * _lfo(n, 0.2, 0.5) * vol

def rumble(d, vol=0.5):
    n = int(d * SR); sw = np.linspace(0.15, 1, n) ** 1.5
    return _bp(rng.standard_normal(n), 30, 220) * sw * vol * 1.4 + _bp(rng.standard_normal(n), 800, 3000) * sw ** 3 * vol * 0.3

def drums(d, vol=0.5):
    n = int(d * SR); y = crowd(d, 0.3); beat = 60 / 112; t = 0.0; k = 0
    while t < d - 0.2:
        L = int(0.25 * SR); tt = np.arange(L) / SR
        f = 70 if k % 4 in (0, 2) else 110
        h = np.sin(2 * np.pi * (f + 60 * np.exp(-tt * 30)) * tt) * np.exp(-tt * (14 if f == 70 else 22)) * 0.9
        i0 = int(t * SR)
        if i0 + L < n: y[i0:i0 + L] += h
        if k % 2 == 1:
            Ls = int(0.12 * SR); ts = np.arange(Ls) / SR
            i1 = int((t + beat / 2) * SR)
            if i1 + Ls < n: y[i1:i1 + Ls] += _bp(rng.standard_normal(Ls), 1500, 5000) * np.exp(-ts * 50) * 0.35
        t += beat / 2 * (1 if k % 2 == 0 else 1); k += 1
    return y * vol

# ---------------- 합성 선율 (피아노 풍 아르페지오 + 패드) ----------------
def _note(f, d, amp=1.0):
    n = int(d * SR); t = np.arange(n) / SR
    y = (np.sin(2 * np.pi * f * t) + 0.35 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 3) + 0.15 * np.sin(2 * np.pi * 3 * f * t) * np.exp(-t * 5))
    env = np.minimum(1, t / 0.008) * np.exp(-t * 2.8)
    return y * env * amp

MOODS = {   # (근음 MIDI, 음계 간격, 템포 BPM, 코드 진행(음계 도수), 음량)
    "calm":   (57, [0, 3, 5, 7, 10], 66, [0, 3, 2, 4], 0.9),     # 단조 펜타토닉, 느리고 잔잔
    "tense":  (50, [0, 1, 3, 5, 7], 58, [0, 1, 0, 3], 0.9),      # 반음이 섞인 긴장
    "bright": (60, [0, 2, 4, 7, 9], 96, [0, 2, 3, 1], 0.8),      # 장조 펜타토닉, 경쾌
}
AMB_MOOD = dict(wind="calm", clock="calm", drone="tense", rumble="tense", crowd="bright", drums="bright", applause="bright", rally="bright")
_mf = lambda m: 440.0 * 2 ** ((m - 69) / 12)

def melody(d, mood="calm", seed=0):
    root, sc, bpm, prog, vol = MOODS[mood]; n = int(d * SR); y = np.zeros(n)
    r = np.random.default_rng(seed); beat = 60 / bpm / 2; t = 0.0; k = 0
    while t < d:
        ch = prog[(k // 8) % len(prog)]
        # 8분음표 아르페지오: 코드 위 음계 음을 오르내림
        idx = [0, 2, 4, 2, 1, 3, 4, 3][k % 8]
        m = root + sc[(ch + idx) % len(sc)] + 12 * ((ch + idx) // len(sc))
        nd = _note(_mf(m), 1.6, 0.5 * (1.15 if k % 4 == 0 else 0.8) * r.uniform(0.9, 1.1))
        i0 = int(t * SR); e = min(n, i0 + len(nd)); y[i0:e] += nd[:e - i0]
        if k % 8 == 0:   # 코드 첫 박에 낮은 베이스 + 멜로디 한 음
            bn = _note(_mf(root - 12 + sc[ch % len(sc)]), 3.0, 0.55); e = min(n, i0 + len(bn)); y[i0:e] += bn[:e - i0]
            if mood != "tense":
                mm = _note(_mf(root + 12 + sc[(ch + 4) % len(sc)]), 2.2, 0.35); e = min(n, i0 + int(0.25 * SR) + len(mm)); y[i0 + int(0.25 * SR):e] += mm[:e - i0 - int(0.25 * SR)]
        t += beat; k += 1
    return y / (np.abs(y).max() or 1) * vol

AMB = dict(drums=drums, wind=wind, rumble=rumble, crowd=crowd, rally=rally, clock=clock, drone=drone, applause=applause)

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

COLD = (10, 40, 70)
def card_temp(p):
    im = Image.new("RGB", (BW, BH), COLD); d = ImageDraw.Draw(im)
    _c(d, "발사 당일 아침 기온", 40, 50, (170, 210, 240))
    _c(d, f"{2 * min(1, p / 0.5):.0f}°C", 80, 220, (255, 255, 255))
    if p > 0.5:
        _c(d, "이전 발사 최저 약 12°C", 620, 56, (170, 210, 240)); _c(d, "훨씬 더 추웠다", 710, 70, GOLD)
    return im

def card_oring(p):
    im = Image.new("RGB", (BW, BH), COLD); d = ImageDraw.Draw(im)
    _c(d, "부스터 연결부의 고무 O링", 40, 52, (170, 210, 240))
    r = 150 - int(45 * min(1, p / 0.6) * 0) ; cx, cy = BW // 2, 270
    d.ellipse((cx - 110, cy - 110, cx + 110, cy + 110), outline=(230, 230, 235), width=30)
    if p > 0.45:
        _c(d, "추우면 탄력을 잃는다", 600, 80, GOLD)
    return im

def card_73(p):
    im = Image.new("RGB", (BW, BH), (60, 20, 20)); d = ImageDraw.Draw(im)
    _c(d, "이륙 후", 50, 56, (240, 200, 200))
    k = min(1, p / 0.75)
    _c(d, f"{int(73 * k)}초", 80, 220, (255, 255, 255))
    if p > 0.8: _c(d, "기체 분해", 620, 110, GOLD)
    return im

def card_32(p):
    im = Image.new("RGB", (BW, BH), COLD); d = ImageDraw.Draw(im)
    _c(d, "우주왕복선 비행 중단", 50, 52, (170, 210, 240))
    _c(d, f"{int(32 * min(1, p / 0.6))}개월", 80, 220, (255, 255, 255))
    if p > 0.6: _c(d, "파인먼 · O링을 얼음물에", 620, 60, GOLD); _c(d, "눌린 고무는 되돌아오지 않았다", 710, 50, (255, 255, 255))
    return im

def card_blank(p):
    return Image.new("RGB", (BW, BH), NAVY)

OPERA = (20, 50, 70)
def card_budget(p):
    im = Image.new("RGB", (BW, BH), OPERA); d = ImageDraw.Draw(im)
    _c(d, "공사 예산", 40, 50, (170, 210, 230))
    k = min(1, p / 0.5)
    _c(d, "700만 달러", 110, 110, (255, 255, 255))
    _c(d, "↓", 235, 80, GOLD)
    if p > 0.3:
        k = min(1, (p - 0.3) / 0.4); v = int(700 + (10200 - 700) * k)
        _c(d, "1억 200만 달러" if k >= 1 else f"{v:,}만 달러", 590, 96, GOLD)
    if p > 0.75:
        _c(d, "14배 초과", 730, 110, (255, 255, 255))
    return im

def card_years(p):
    im = Image.new("RGB", (BW, BH), OPERA); d = ImageDraw.Draw(im)
    _c(d, "공사 기간", 40, 50, (170, 210, 230))
    k = min(1, p / 0.6)
    d.text((70, 130), "계획 4년", font=_font(54, True), fill=(255, 255, 255))
    d.rounded_rectangle((70, 200, 70 + int(860 * 4 / 14), 250), 10, fill=(120, 190, 230))
    if p > 0.25:
        k2 = min(1, (p - 0.25) / 0.5)
        d.text((70, 600), f"실제 {int(14 * k2)}년", font=_font(54, True), fill=GOLD)
        d.rounded_rectangle((70, 670, 70 + int(860 * 14 / 14 * k2), 720), 10, fill=GOLD)
    return im

FEST = (70, 20, 60)
def card_name(p):
    im = Image.new("RGB", (BW, BH), FEST); d = ImageDraw.Draw(im)
    _c(d, "Sinulog", 40, 80, (255, 220, 120))
    if p > 0.3: _c(d, "= 물살 (세부어 sulog)", 150, 54, (255, 255, 255))
    # 물결
    for r in range(3):
        pts = [(x, 620 + r * 70 + int(24 * np.sin((x + p * 500 + r * 90) / 70))) for x in range(0, BW, 8)]
        d.line(pts, fill=(120, 190, 240), width=10)
    return im

def card_steps(p):
    im = Image.new("RGB", (BW, BH), FEST); d = ImageDraw.Draw(im)
    _c(d, "신루궁 춤 스텝", 40, 54, (255, 220, 120))
    seq = [(1, (255, 220, 120)), (1, (255, 220, 120)), (-1, (120, 190, 240))]
    for k, (sd, col) in enumerate(seq):
        if p > 0.12 + k * 0.22:
            cx = 250 + k * 250; cy = 700
            pts = [(cx - 90 * sd, cy - 90), (cx + 90 * sd, cy), (cx - 90 * sd, cy + 90)]
            d.polygon(pts, fill=col)
    if p > 0.8:
        _c(d, "앞 · 앞 · 뒤", 840, 60, (255, 255, 255))
    return im

def card_mix(p):
    im = Image.new("RGB", (BW, BH), FEST); d = ImageDraw.Draw(im)
    _c(d, "토착 신을 향한 춤", 60, 60, (255, 255, 255))
    if p > 0.3: _c(d, "+", 160, 90, (255, 220, 120)); _c(d, "1521 성니뇨 신앙", 270, 60, (255, 255, 255))
    if p > 0.6: _c(d, "= 신루궁", 640, 130, (255, 220, 120))
    return im

GOV = (40, 45, 30)
def card_charter(p):
    im = Image.new("RGB", (BW, BH), GOV); d = ImageDraw.Draw(im)
    _c(d, "왕실 특허 회사의 통치", 40, 50, (220, 210, 160))
    x0, x1 = 110, 890; d.line((x0, 700, x1, 700), fill=(220, 210, 160), width=8)
    k = min(1, p / 0.7)
    d.line((x0, 700, x0 + int((x1 - x0) * k), 700), fill=GOLD, width=18)
    for yr, fx in ((1886, 0.0), (1900, 1.0)):
        xx = x0 + int((x1 - x0) * fx); d.ellipse((xx - 16, 684, xx + 16, 716), fill=(255, 255, 255))
        d.text((xx - 70, 740), str(yr), font=_font(56, True), fill=(255, 255, 255))
    if p > 0.75: _c(d, "약 14년", 590, 70, GOLD)
    return im

def card_price(p):
    im = Image.new("RGB", (BW, BH), GOV); d = ImageDraw.Draw(im)
    _c(d, "1900년 영국 정부가 지불한 금액", 40, 46, (220, 210, 160))
    k = min(1, p / 0.6); v = int(865000 * k)
    _c(d, f"£{v:,}", 120, 150, (255, 255, 255))
    if p > 0.65: _c(d, "회사는 영토를 정부에 넘겼다", 620, 54, GOLD)
    return im

BAL = (35, 40, 55)
def card_dog(p):
    im = Image.new("RGB", (BW, BH), BAL); d = ImageDraw.Draw(im)
    _c(d, "1925년 10월 · 그리스-불가리아 국경", 40, 46, (190, 200, 225))
    _c(d, "개 1마리", 130, 130, (255, 255, 255))
    if p > 0.3: _c(d, "↓", 290, 90, GOLD)
    if p > 0.5: _c(d, "국경 넘은 병사에 총성", 600, 60, (255, 255, 255))
    if p > 0.75: _c(d, "그리스군 침공", 700, 100, GOLD)
    return im

def card_fine(p):
    im = Image.new("RGB", (BW, BH), BAL); d = ImageDraw.Draw(im)
    _c(d, "국제연맹 결정", 40, 52, (190, 200, 225))
    _c(d, "즉시 철수", 120, 130, (255, 255, 255))
    if p > 0.5:
        _c(d, "그리스가 낸 배상금", 600, 50, (190, 200, 225))
        _c(d, f"£{int(45000 * min(1, (p - 0.5) / 0.35)):,}", 680, 130, GOLD)
    return im

BER = (28, 28, 34)
def card_quote(p):
    im = Image.new("RGB", (BW, BH), BER); d = ImageDraw.Draw(im)
    _c(d, "기자의 질문", 40, 46, (180, 180, 195))
    _c(d, "\"언제부터 시행됩니까?\"", 110, 66, (255, 255, 255))
    if p > 0.45:
        _c(d, "대변인의 대답", 600, 46, (180, 180, 195))
        _c(d, "\"지금 당장,", 670, 80, GOLD); _c(d, "지체 없이\"", 770, 80, GOLD)
    return im

def card_night(p):
    im = Image.new("RGB", (BW, BH), BER); d = ImageDraw.Draw(im)
    rows = [("18:53", "기자회견에서 발표"), ("20:30", "검문소에 첫 인파"), ("23:30", "차단기가 올라갔다")]
    for i, (t, m) in enumerate(rows):
        if p > 0.08 + i * 0.27:
            d.text((90, 40 + i * 110), t, font=_font(64, True), fill=GOLD)
            d.text((380, 58 + i * 110), m, font=_font(44, False), fill=(255, 255, 255))
    if p > 0.85:
        _c(d, "장벽 28년", 640, 120, (255, 255, 255))
    return im

SUN = (40, 22, 12)
def card_time(p):
    im = Image.new("RGB", (BW, BH), SUN); d = ImageDraw.Draw(im)
    rows = [("9월 1일 낮", "태양 폭발 관측", (255, 190, 90)), ("하루도 안 돼", "폭풍이 지구에 닿았다", (255, 255, 255)), ("9월 2일 새벽", "전신선이 불꽃을 튀겼다", (255, 120, 90))]
    for i, (t, m, col) in enumerate(rows):
        if p > 0.08 + i * 0.27:
            d.text((70, 30 + i * 135), t, font=_font(70, True), fill=col)
            d.text((70, 112 + i * 135), m, font=_font(46, False), fill=(235, 225, 215))
    return im

ASH = (34, 34, 40)
def card_cold(p):
    im = Image.new("RGB", (BW, BH), ASH); d = ImageDraw.Draw(im)
    _c(d, "1816년 전 지구 평균기온", 40, 46, (190, 200, 215))
    k = min(1, p / 0.6)
    _c(d, f"-{0.7 * k:.1f}°C" if k < 1 else "-0.4~0.7°C", 110, 150, (150, 200, 255))
    if p > 0.6:
        _c(d, "유럽의 여름 기온", 560, 46, (190, 200, 215)); _c(d, "1766~2000년 중 최저", 640, 64, GOLD)
    return im

# ---------------- 구성 ----------------
import glob
def V(idx, n):
    """Actions 에서 받은 장면 이미지(visuals/<번호>_*/scene_NN.*). 없으면 None → 대체 카드."""
    c = sorted(glob.glob(f"visuals/{int(idx):04d}_*/scene_{n:02d}.*"))
    return max(c, key=os.path.getmtime) if c else None      # AI 로 새로 만든 장면이 검색 사진보다 나중이라 우선

M = "my_images/1119_%s.jpg"
M2 = "my_images/1120_%s.jpg"
SPEC_1119 = [  # (길이, 시각, 자막, 현장음)
    (4.0, ("img", M % "02", 1.0, 1.12), "2010년 윔블던 1회전", "crowd"),
    (4.0, ("card", card_vs), "이스너 vs 마위", "crowd"),
    (5.0, ("img", M % "14", 1.1, 1.0), "4세트 뒤 어둠에 중단", "rally"),
    (5.5, ("card", card_score), "5세트는 타이브레이크가 없다", "drone"),
    (4.5, ("img", M % "13", 1.0, 1.12), "경기는 3일째로", "clock"),
    (5.5, ("card", card_counter), "11시간 5분", "clock"),
    (4.5, ("img", M % "11", 1.12, 1.0), "70-68 이스너 승", "applause"),
]
SPEC_1120 = [
    (4.5, ("img", M2 % "02", 1.0, 1.12), "1986년 1월 28일", "wind"),
    (5.0, ("card", card_temp), "발사 당일 아침 2°C", "wind"),
    (4.5, ("card", card_oring), "문제는 고무 링 하나", "drone"),
    (4.5, ("img", M2 % "07", 1.12, 1.0), "엔지니어들은 연기를 권고했다", "clock"),
    (5.0, ("card", card_73), "발사는 그대로 진행됐다", "rumble"),
    (4.0, ("img", M2 % "11", 1.0, 1.1), "승무원 7명", "drone"),
    (5.0, ("card", card_32), "비행은 32개월 멈췄다", "wind"),
]
SPEC_1122 = [
    (4.0, ("img", V(1122, 1), 1.0, 1.12), "시드니 오페라하우스", "wind"),
    (5.5, ("card", card_budget), "예산은 14배로 불어났다", "drone"),
    (4.5, ("img", V(1122, 3), 1.12, 1.0), "1959년 공사 시작 · 4년 계획", "clock"),
    (5.0, ("card", card_years), "실제로는 14년이 걸렸다", "clock"),
    (4.5, ("img", V(1122, 6), 1.0, 1.12), "곡면 지붕 해법은 1961년에야", "drone"),
    (4.5, ("img", V(1122, 7), 1.12, 1.0), "설계자는 1966년 사임", "wind"),
    (4.5, ("img", V(1122, 11), 1.0, 1.1), "1973년 개관 · 복권으로 충당", "crowd"),
]
SPEC_564 = [
    (4.0, ("img", V(564, 2), 1.0, 1.12), "필리핀 세부 · 1월", "crowd"),
    (4.5, ("card", card_name), "신루궁은 물살이라는 뜻", "wind"),
    (5.0, ("img", V(564, 3), 1.12, 1.0), "북소리에 맞춰 춤을 춘다", "drums"),
    (5.0, ("card", card_steps), "두 걸음 앞으로, 한 걸음 뒤로", "drums"),
    (4.5, ("img", V(564, 4), 1.0, 1.12), "1521년 마젤란이 성니뇨상을 전했다", "crowd"),
    (4.5, ("card", card_mix), "옛 의식이 새 신앙과 만났다", "drone"),
    (4.5, ("img", V(564, 6), 1.0, 1.1), "매년 1월 셋째 일요일", "drums"),
]
SPEC_650 = [
    (4.5, ("img", V(650, 1), 1.0, 1.12), "1886년 영국 왕실 특허", "wind"),
    (5.0, ("card", card_charter), "회사가 나라를 다스렸다", "clock"),
    (5.0, ("img", V(650, 2), 1.12, 1.0), "무역 독점 · 자체 무력", "drone"),
    (5.0, ("img", V(650, 6), 1.0, 1.12), "상인이 곧 통치자였다", "crowd"),
    (5.0, ("card", card_price), "정부가 영토를 사들였다", "clock"),
    (4.5, ("img", V(650, 3), 1.12, 1.0), "1900년 직접 통치로 전환", "wind"),
]
SPEC_880 = [
    (4.0, ("img", V(880, 1), 1.0, 1.12), "1925년 6월 24일", "wind"),
    (4.5, ("img", V(880, 2), 1.12, 1.0), "총성 없이 정권을 잡았다", "drone"),
    (5.0, ("img", V(880, 3), 1.0, 1.12), "그해 가을, 개 한 마리가 국경을 넘었다", "crowd"),
    (5.0, ("card", card_dog), "개를 쫓던 병사가 쓰러졌다", "drone"),
    (4.5, ("img", V(880, 5), 1.12, 1.0), "그리스는 불가리아를 침공했다", "rumble"),
    (5.0, ("card", card_fine), "국제연맹이 제동을 걸었다", "clock"),
    (4.5, ("img", V(880, 7), 1.0, 1.12), "1926년 8월 반쿠데타로 실각", "wind"),
]
SPEC_1123 = [
    (4.0, ("img", V(1123, 3), 1.0, 1.12), "1989년 11월 9일 저녁", "crowd"),
    (4.5, ("img", V(1123, 2), 1.12, 1.0), "6시 53분, 동독 기자회견", "clock"),
    (5.5, ("card", card_quote), "한마디가 모든 걸 바꿨다", "drone"),
    (4.5, ("img", V(1123, 14), 1.0, 1.12), "원래 계획은 다음 날부터였다", "wind"),
    (5.5, ("card", card_night), "그날 밤의 세 시각", "clock"),
    (4.5, ("img", V(1123, 5), 1.0, 1.12), "검문소에 몰려든 시민들", "crowd"),
    (4.5, ("img", V(1123, 11), 1.12, 1.0), "초소장은 명령 없이 문을 열었다", "drone"),
    (4.5, ("img", V(1123, 13), 1.0, 1.1), "28년 만에 장벽이 열렸다", "applause"),
]
SPEC_1125 = [
    (4.0, ("img", V(1125, 1), 1.0, 1.12), "1859년 9월 1일 · 영국", "wind"),
    (4.5, ("img", V(1125, 2), 1.12, 1.0), "천문학자가 태양의 폭발을 봤다", "drone"),
    (5.5, ("card", card_time), "하루도 안 돼 도착한 폭풍", "clock"),
    (4.5, ("img", V(1125, 3), 1.0, 1.12), "전신 기사들이 감전됐다", "rumble"),
    (4.5, ("img", V(1125, 4), 1.12, 1.0), "전신 용지에 불이 붙었다", "clock"),
    (5.0, ("img", V(1125, 7), 1.0, 1.12), "배터리를 뽑아도 메시지가 갔다", "drone"),
    (4.5, ("img", V(1125, 8), 1.12, 1.0), "오로라가 쿠바까지 내려왔다", "wind"),
    (4.5, ("img", V(1125, 9), 1.0, 1.1), "지금이라면 전력망이 위험하다", "drone"),
]
SPEC_1126 = [
    (4.0, ("img", V(1126, 1), 1.0, 1.12), "1815년 4월, 탐보라 화산 폭발", "rumble"),
    (4.5, ("img", V(1126, 2), 1.12, 1.0), "재가 하늘을 덮었다", "drone"),
    (5.5, ("card", card_cold), "이듬해, 지구가 식었다", "wind"),
    (4.5, ("img", V(1126, 3), 1.0, 1.12), "1816년 6월, 뉴욕과 메인에 눈", "wind"),
    (4.5, ("img", V(1126, 4), 1.12, 1.0), "서리가 작물을 죽였다", "clock"),
    (4.5, ("img", V(1126, 5), 1.0, 1.12), "유럽은 끝없이 비가 내렸다", "drone"),
    (4.5, ("img", V(1126, 6), 1.12, 1.0), "제네바 호수의 빌라 디오다티", "rumble"),
    (5.0, ("img", V(1126, 7), 1.0, 1.1), "그 음울한 여름에 프랑켄슈타인이 구상됐다", "clock"),
]
TOPICS = {"1126": (SPEC_1126, "1816년", "여름이 오지 않았다"),
          "1125": (SPEC_1125, "하늘이 전신선을", "움직인 날"),
          "1123": (SPEC_1123, "말실수 한마디에", "장벽이 열렸다"),
          "880": (SPEC_880, "개 한 마리 때문에", "전쟁이 벌어졌다"),
          "650": (SPEC_650, "회사가 다스린", "나이지리아"),
          "564": (SPEC_564, "두 걸음 앞으로", "한 걸음 뒤로"),
          "1122": (SPEC_1122, "예산 14배 넘긴", "시드니 오페라하우스"),
          "1119": (SPEC_1119, "11시간 5분짜리", "1회전 한 경기"),
          "1120": (SPEC_1120, "고무 링 하나가", "챌린저를 무너뜨렸다")}
CAP_CENTER_Y = int((IMG_BOX[1] + IMG_BOX[3]) / 2 - subtitles.CAP_H + 6 + 55)

def _img(path):
    return ImageOps.fit(Image.open(path).convert("RGB"), (int(BW * 1.15), int(BH * 1.15)), Image.LANCZOS)

def build(out, topic="1119"):
    SPEC, t1, t2 = TOPICS[topic]
    tpl = np.asarray(layout.make_template(t1, t2, ""))
    ov = layout.make_corner_overlay(); ova = np.asarray(ov)
    segs, t0 = [], 0.0
    for dur, vis, cap, amb in SPEC:
        segs.append((t0, t0 + dur, vis, cap, amb)); t0 += dur
    total = t0
    segs = [(a, b, ("card", card_blank) if v[0] == "img" and not (v[1] and os.path.exists(v[1])) else v, c, m) for a, b, v, c, m in segs]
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
    if os.environ.get("MUSIC", "1") != "0":      # 장면 분위기에 맞는 선율 (현장음 아래에 깔림)
        for gi, (a, b, _, _, amb) in enumerate(segs):
            d = (b - a) + 1.4; m = melody(d, AMB_MOOD.get(amb, "calm"), seed=gi) * 0.9
            m[:X] *= np.linspace(0, 1, X); m[-X:] *= np.linspace(1, 0, X)
            s0 = int((a - 0.7) * SR); lo = max(0, s0)
            au[lo:min(n, s0 + len(m))] += m[lo - s0: lo - s0 + min(n, s0 + len(m)) - lo]
    au = au / (np.abs(au).max() or 1) * 0.8
    au[:int(0.3 * SR)] *= np.linspace(0, 1, int(0.3 * SR)); au[-int(1.0 * SR):] *= np.linspace(1, 0, int(1.0 * SR))
    if os.environ.get("TYPE_SFX", "1") != "0":      # 자막 타이핑 소리: 글자가 나오는 순간마다 짧은 '톡'
        L = int(0.07 * SR); tt = np.arange(L) / SR
        for a, b, _, cap, _ in segs:
            nn = chars(cap)
            for j in range(1, nn + 1):
                t_j = max(a + (b - a) * 0.55 * (j - 1) / nn, a + 0.15) + 0.02
                # 타자기: 딱! (날카로운 충격음 + 금속 울림) — 글자마다 세기 조금씩 다르게
                hit = _bp(rng.standard_normal(L), 1200, 6500) * np.exp(-tt * 260)
                ring = np.sin(2 * np.pi * rng.uniform(2300, 2700) * tt) * np.exp(-tt * 120) * 0.35
                body = np.sin(2 * np.pi * 180 * tt) * np.exp(-tt * 90) * 0.5
                click = (hit + ring + body) * rng.uniform(0.40, 0.52)
                i0 = int(t_j * SR)
                if i0 + L < n: au[i0:i0 + L] += click
            # 문구가 다 쳐지면 캐리지 리턴 '띵'
            t_e = a + (b - a) * 0.55 + 0.12
            Lb = int(0.5 * SR); tb = np.arange(Lb) / SR
            bell = (np.sin(2 * np.pi * 2637 * tb) + 0.4 * np.sin(2 * np.pi * 5274 * tb)) * np.exp(-tb * 7) * 0.12
            i0 = int(t_e * SR)
            if i0 + Lb < n: au[i0:i0 + Lb] += bell
        au = np.clip(au, -0.98, 0.98)
    wav = "/tmp/silent_amb.wav"
    with wave.open(wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((au * 32767).astype(np.int16).tobytes())
    clip = VideoClip(frame, duration=total).set_audio(AudioFileClip(wav))
    clip.write_videofile(out, fps=FPS, codec="libx264", audio_codec="aac", preset="medium", bitrate="6000k", logger=None)
    return out

if __name__ == "__main__":
    tp = sys.argv[1] if len(sys.argv) > 1 else "1119"
    print(build(sys.argv[2] if len(sys.argv) > 2 else f"/tmp/out/silent_{tp}.mp4", tp))
