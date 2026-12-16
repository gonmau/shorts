# -*- coding: utf-8 -*-
"""롱폼 배경음악: 시나리오의 분위기(mood) 흐름에 맞춰 직접 합성(저작권 문제 없음)하고, 내레이션이 나올 때 자동으로 줄여서(덕킹) 영상에 섞는다.

mood: mystery(오프닝·궁금증) / tension(조여 오는 긴장) / tension_high(긴장 고조) / climax(절정, 맥박 빠름) /
      stall(엔진이 멈춘 직후: 거의 정적 + 낮은 울림) / suspense(조용한 긴장 유지) / peak(착륙 직전 최고조) / relief(안도·마무리)
timeline = [(시작초, 끝초, mood), ...]  -> make(total_sec, timeline, out_wav)
"""
import re
import subprocess
from pathlib import Path

import numpy as np

SR = 32000
NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def hz(note, octv):
    return 440.0 * 2 ** ((NOTE[note[0]] + (1 if "#" in note else 0) + (-1 if "b" in note[1:] else 0) - 9) / 12.0 + (octv - 4))


def _t(n):
    return np.arange(n) / SR


def _env(n, a, r):
    e = np.ones(n)
    na, nr = max(1, int(a * SR)), max(1, int(r * SR))
    e[:na] = np.linspace(0, 1, na) if na < n else np.linspace(0, 1, n)
    if nr < n:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def pad(freqs, dur, vol=0.12, bright=0.35, drift=0.15, seed=0):
    """느리게 일렁이는 패드: 살짝 어긋난 사인 여러 개(코러스) + 약한 배음"""
    n = int(dur * SR)
    t = _t(n)
    rng = np.random.default_rng(seed)
    y = np.zeros(n)
    for f in freqs:
        for det in (-0.004, 0.0, 0.004):
            ph = rng.uniform(0, 6.28)
            lfo = 1 + drift * 0.02 * np.sin(2 * np.pi * rng.uniform(0.05, 0.2) * t + ph)
            y += np.sin(2 * np.pi * f * (1 + det) * t * lfo + ph)
            y += bright * 0.5 * np.sin(2 * np.pi * 2 * f * (1 + det) * t + ph)
    y /= max(1, len(freqs) * 3)
    return y * vol * _env(n, 2.0, 2.0)


def pulse(f, dur, bpm, vol=0.2, accel=0.0, duty=0.45, seed=1):
    """낮은 맥박(심장 박동 같은 저음). accel>0 이면 점점 빨라진다."""
    n = int(dur * SR)
    out = np.zeros(n)
    t0, b = 0.0, 60.0 / bpm
    while t0 < dur:
        i = int(t0 * SR)
        m = min(int(0.32 * SR), n - i)
        if m <= 0:
            break
        tt = np.arange(m) / SR
        k = np.sin(2 * np.pi * (f + 40 * np.exp(-tt * 18)) * tt) * np.exp(-tt * 9)
        out[i:i + m] += k * vol
        t0 += b * (1 - accel * min(t0 / max(dur, 1), 1))
    return out


def bells(freqs, dur, every=(3.5, 6.5), vol=0.05, seed=2):
    """드문드문 울리는 맑은 종소리(궁금증·여운)"""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    out = np.zeros(n)
    t0 = rng.uniform(*every)
    while t0 < dur - 2.5:
        f = rng.choice(freqs)
        i = int(t0 * SR)
        m = min(int(3.0 * SR), n - i)
        tt = np.arange(m) / SR
        out[i:i + m] += (np.sin(2 * np.pi * f * tt) + 0.4 * np.sin(2 * np.pi * 2.76 * f * tt)) * np.exp(-tt * 1.6) * vol
        t0 += rng.uniform(*every)
    return out


def riser(dur, f0, f1, vol=0.07):
    n = int(dur * SR)
    t = _t(n)
    f = f0 * (f1 / f0) ** (t / dur)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return (np.sin(ph) + 0.5 * np.sin(2 * ph)) * vol * np.linspace(0.05, 1, n) ** 2


def arp(notes, dur, bpm=72, vol=0.07):
    """부드러운 피아노풍 분산 화음(안도·마무리)"""
    n = int(dur * SR)
    out = np.zeros(n)
    step = 60.0 / bpm / 2
    k, t0 = 0, 0.0
    while t0 < dur - 1.0:
        f = notes[k % len(notes)]
        i = int(t0 * SR)
        m = min(int(2.2 * SR), n - i)
        tt = np.arange(m) / SR
        out[i:i + m] += (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * 2 * f * tt)) * np.exp(-tt * 2.2) * vol
        t0 += step
        k += 1
    return out


# 한 영상은 하나의 조(A단조 / relative C장조)로 통일해 분위기가 바뀌어도 음이 어긋나지 않게 한다
CH = {
    "Am": [hz("A", 2), hz("E", 3), hz("A", 3), hz("C", 4)],
    "F": [hz("F", 2), hz("C", 3), hz("F", 3), hz("A", 3)],
    "C": [hz("C", 3), hz("G", 3), hz("C", 4), hz("E", 4)],
    "G": [hz("G", 2), hz("D", 3), hz("G", 3), hz("B", 3)],
    "Dm": [hz("D", 3), hz("A", 3), hz("D", 4), hz("F", 4)],
    "E": [hz("E", 2), hz("B", 2), hz("E", 3), hz("G#", 3)],
    "Em": [hz("E", 2), hz("B", 2), hz("E", 3), hz("G", 3)],
}
PENTA = [hz("A", 4), hz("C", 5), hz("D", 5), hz("E", 5), hz("G", 5), hz("A", 5)]


def lowpass(y, cutoff):
    """FFT 저역 통과(부드럽게): 사인 합성의 날카로운 윗소리를 눌러 따뜻하게"""
    Y = np.fft.rfft(y)
    f = np.fft.rfftfreq(len(y), 1 / SR)
    Y *= 1.0 / (1.0 + (f / cutoff) ** 4)
    return np.fft.irfft(Y, len(y))


def noise_swell(dur, vol=0.05, lo=300, hi=2500, seed=3):
    """riser 대신 쓰는 필터 잡음 상승음(귀에 거슬리는 사인 삐- 소리 방지)"""
    n = int(dur * SR)
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(n)
    x = lowpass(x, hi)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    X[f < lo] = 0
    x = np.fft.irfft(X, n)
    x /= max(np.abs(x).max(), 1e-6)
    return x * vol * np.linspace(0.02, 1, n) ** 2.2


def chord_seq(names, dur, seg, vol, bright=0.25, seed=0):
    """코드 진행 패드: seg초마다 코드가 바뀌고 앞뒤로 겹쳐(크로스페이드) 자연스럽게 이어진다"""
    n = int(dur * SR)
    y = np.zeros(n)
    k = 0
    while k * seg < dur:
        d = min(seg + 2.0, dur - k * seg)
        p = pad(CH[names[k % len(names)]], d, vol, bright, seed=seed + k)
        i = int(k * seg * SR)
        y[i:i + len(p)] += p[:max(0, n - i)]
        k += 1
    return y


def motif(dur, notes, every=(4.0, 7.0), vol=0.05, seed=2):
    """드문드문 울리는 부드러운 건반음(짧은 선율 조각, 펜타토닉이라 어느 코드와도 어울림)"""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    out = np.zeros(n)
    t0 = rng.uniform(*every)
    last = 2
    while t0 < dur - 3.0:
        for j in range(rng.integers(2, 4)):
            last = int(np.clip(last + rng.choice([-2, -1, 1, 2]), 0, len(notes) - 1))
            f = notes[last]
            i = int((t0 + j * 0.55) * SR)
            m = min(int(2.6 * SR), n - i)
            if m <= 0:
                break
            tt = np.arange(m) / SR
            out[i:i + m] += (np.sin(2 * np.pi * f * tt) + 0.25 * np.sin(2 * np.pi * 2 * f * tt)) * np.exp(-tt * 2.4) * vol * (1 - 0.15 * j)
        t0 += rng.uniform(*every)
    return out


def reverb(y, wet=0.28, sec=2.6, seed=11):
    """간단한 공간감(잔향): 지수로 줄어드는 잡음과 합성곱"""
    rng = np.random.default_rng(seed)
    m = int(sec * SR)
    ir = rng.standard_normal(m) * np.exp(-np.arange(m) / SR * 3.2)
    ir = lowpass(ir, 3500)
    ir /= np.abs(ir).sum() ** 0.5 * 6
    n = len(y) + m
    N = 1 << (n - 1).bit_length()
    w = np.fft.irfft(np.fft.rfft(y, N) * np.fft.rfft(ir, N), N)[:len(y)]
    return y * (1 - wet * 0.5) + w * wet * 3.0


def render_mood(mood, dur, seed=0):
    n = int(dur * SR)
    A1 = hz("A", 1)
    if mood == "mystery":
        y = chord_seq(["Am", "F", "C", "Em"], dur, 8.0, 0.11, seed=seed) + motif(dur, PENTA, (4.5, 7.5), 0.05, seed)
    elif mood == "tension":
        y = chord_seq(["Am", "Am", "F", "E"], dur, 8.0, 0.10, bright=0.15, seed=seed) + pulse(A1, dur, 56, 0.09, 0.08, seed=seed) + motif(dur, PENTA[:4], (7.0, 11.0), 0.03, seed + 3)
    elif mood == "tension_high":
        y = chord_seq(["Am", "F", "Dm", "E"], dur, 5.0, 0.11, bright=0.2, seed=seed) + pulse(A1, dur, 72, 0.13, 0.15, seed=seed) + noise_swell(dur, 0.04, seed=seed)
    elif mood == "climax":
        y = chord_seq(["Am", "F", "C", "E"], dur, 4.0, 0.12, bright=0.3, seed=seed) + pulse(A1, dur, 96, 0.18, 0.1, seed=seed) + noise_swell(dur, 0.07, 400, 3500, seed)
    elif mood == "stall":
        y = pad([A1, hz("E", 2)], dur, 0.06, bright=0.05, seed=seed) + motif(dur, [hz("A", 5), hz("E", 5)], (6.0, 9.0), 0.02, seed)
    elif mood == "suspense":
        y = chord_seq(["Am", "E", "Am", "F"], dur, 7.0, 0.09, bright=0.15, seed=seed) + pulse(A1, dur, 60, 0.07, 0.0, seed=seed) + motif(dur, PENTA, (6.0, 9.0), 0.03, seed)
    elif mood == "peak":
        y = chord_seq(["Am", "F", "C", "E"], dur, 3.5, 0.12, bright=0.3, seed=seed) + pulse(A1, dur, 104, 0.2, 0.12, seed=seed) + noise_swell(dur, 0.09, 500, 4000, seed)
    elif mood == "relief":
        y = chord_seq(["C", "G", "Am", "F"], dur, max(4.0, dur / 4), 0.11, bright=0.2, seed=seed)
        y += arp([hz("C", 4), hz("E", 4), hz("G", 4), hz("E", 4), hz("D", 4), hz("G", 4), hz("A", 4), hz("C", 5)], dur, 60, 0.05)
    else:
        y = chord_seq(["Am", "F"], dur, 8.0, 0.09, seed=seed)
    return lowpass(y[:n], 2400)


def make(total, timeline, out_wav, fade=2.5):
    n = int(total * SR) + SR
    mix = np.zeros(n)
    for k, (a, b, mood) in enumerate(timeline):
        a = max(0.0, a - (fade / 2 if k else 0.0))
        b = min(total, b + fade / 2)
        if b - a < 2.0:
            continue
        y = render_mood(mood, b - a, seed=k * 7)
        y = y * _env(len(y), fade, fade)
        i = int(a * SR)
        mix[i:i + len(y)] += y
    mix = reverb(mix[:int(total * SR)])
    mix /= max(np.abs(mix).max(), 1e-6) / 0.9
    st = np.stack([mix, np.roll(mix, int(0.011 * SR))], 1)          # 아주 약한 스테레오 폭
    pcm = (np.clip(st, -1, 1) * 32767).astype("<i2")
    import wave
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return out_wav


def _rms_db(path):
    r = subprocess.run(["ffmpeg", "-i", str(path), "-vn", "-af", "astats=metadata=0", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.findall(r"RMS level dB: (-?[\d.]+)", r)
    return float(m[-1]) if m else -30.0


def mix_into(video_in, bgm_wav, video_out, level=0.38, thr=0.015, ratio=12, rel_db=None):
    """rel_db 를 주면 배경음을 '목소리보다 rel_db 만큼 작게'(실제 음량 측정 기준) 맞춘다. level/thr/ratio 는 그때 무시하고 약한 덕킹만 건다."""
    if rel_db is not None:
        level = 10 ** ((_rms_db(video_in) - rel_db - _rms_db(bgm_wav)) / 20)
        thr, ratio = 0.05, 2.5
    """내레이션이 나올 때 배경음악을 눌러(sidechain) 섞는다. 영상은 다시 인코딩하지 않고 오디오만 새로 인코딩."""
    fc = (f"[1:a]volume={level}[b];[b][0:a]sidechaincompress=threshold={thr}:ratio={ratio}:attack=10:release=700[bd];"
          f"[0:a][bd]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]")
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video_in), "-i", str(bgm_wav), "-filter_complex", fc,
                        "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(video_out)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-300:])
    return video_out


if __name__ == "__main__":
    import sys
    tl = [(0, 12, "mystery"), (12, 24, "tension"), (24, 36, "tension_high"), (36, 48, "climax"), (48, 56, "stall"), (56, 70, "suspense"), (70, 82, "peak"), (82, 100, "relief")]
    make(100, tl, sys.argv[1] if len(sys.argv) > 1 else "/tmp/bgm_test.wav")
    print("ok")
