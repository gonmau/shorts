# -*- coding: utf-8 -*-
"""롱폼 배경음악: 시나리오의 분위기(mood) 흐름에 맞춰 직접 합성(저작권 문제 없음)하고, 내레이션이 나올 때 자동으로 줄여서(덕킹) 영상에 섞는다.

mood: mystery(오프닝·궁금증) / tension(조여 오는 긴장) / tension_high(긴장 고조) / climax(절정, 맥박 빠름) /
      stall(엔진이 멈춘 직후: 거의 정적 + 낮은 울림) / suspense(조용한 긴장 유지) / peak(착륙 직전 최고조) / relief(안도·마무리)
timeline = [(시작초, 끝초, mood), ...]  -> make(total_sec, timeline, out_wav)
"""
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


def render_mood(mood, dur, seed=0):
    n = int(dur * SR)
    A1, A2, A3 = hz("A", 1), hz("A", 2), hz("A", 3)
    if mood == "mystery":
        y = pad([A2, hz("E", 3), hz("C", 4)], dur, 0.13, seed=seed) + bells([hz("E", 5), hz("A", 5), hz("C", 6)], dur, (3.5, 6.0), 0.05, seed)
    elif mood == "tension":
        y = pad([A1, A2, hz("E", 3)], dur, 0.12, seed=seed) + pulse(A1 * 1.0, dur, 58, 0.16, 0.12, seed=seed) + pad([hz("A#", 3)], dur, 0.025, seed=seed + 5)
    elif mood == "tension_high":
        y = pad([A1, A2, hz("E", 3), hz("A#", 3)], dur, 0.12, seed=seed) + pulse(A1, dur, 76, 0.2, 0.18, seed=seed) + riser(dur, 220, 660, 0.04)
    elif mood == "climax":
        y = pad([A1, A2, hz("E", 3), hz("A#", 3), hz("C#", 4)], dur, 0.13, seed=seed) + pulse(A1, dur, 100, 0.26, 0.1, seed=seed) + riser(dur, 180, 900, 0.07)
    elif mood == "stall":
        y = pad([A1, hz("E", 2)], dur, 0.07, bright=0.1, seed=seed) + bells([hz("A", 6)], dur, (5.5, 8.0), 0.02, seed)
    elif mood == "suspense":
        y = pad([hz("D", 2), hz("A", 2), hz("F", 3)], dur, 0.12, seed=seed) + pulse(hz("D", 1), dur, 64, 0.1, 0.0, seed=seed) + bells([hz("A", 5), hz("D", 6)], dur, (5.0, 8.0), 0.035, seed)
    elif mood == "peak":
        y = pad([hz("D", 2), hz("A", 2), hz("F", 3), hz("C#", 4)], dur, 0.13, seed=seed) + pulse(hz("D", 1), dur, 108, 0.28, 0.12, seed=seed) + riser(dur, 200, 1100, 0.09)
    elif mood == "relief":
        ch = [(hz("C", 3), hz("E", 3), hz("G", 3)), (hz("G", 2), hz("B", 2), hz("D", 3)), (hz("A", 2), hz("C", 3), hz("E", 3)), (hz("F", 2), hz("A", 2), hz("C", 3))]
        seg = max(4.0, dur / 4)
        y = np.zeros(n)
        for k in range(int(np.ceil(dur / seg))):
            i = int(k * seg * SR)
            p = pad(ch[k % 4], min(seg + 1.5, dur - k * seg), 0.12, 0.3, seed=seed + k)
            y[i:i + len(p)] += p[:max(0, n - i)]
        y += arp([hz("C", 4), hz("E", 4), hz("G", 4), hz("E", 4), hz("D", 4), hz("G", 4), hz("A", 4), hz("C", 5)], dur, 66, 0.06)
    else:
        y = pad([A2, hz("E", 3)], dur, 0.1, seed=seed)
    return y[:n]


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
    mix = mix[:int(total * SR)]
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


def mix_into(video_in, bgm_wav, video_out, level=0.55):
    """내레이션이 나올 때 배경음악을 눌러(sidechain) 섞는다. 영상은 다시 인코딩하지 않고 오디오만 새로 인코딩."""
    fc = (f"[1:a]volume={level}[b];[b][0:a]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=500[bd];"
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
