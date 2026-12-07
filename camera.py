# -*- coding: utf-8 -*-
"""장면 내용에 맞춰 카메라 무빙(줌·팬·틸트·펀치인·핸드헬드)을 고른다.

예전: 6가지 무빙을 장면 순서대로 돌려 씀(내용과 무관). 지금(CAMERA=smart, 기본): 장면의 대사·길이·순서를 보고 고른다.
CAMERA=classic 이면 예전 방식. 모션 하나는 dict: z=(시작,끝) 줌 비율(0~1, ZOOM 크기를 곱함), px/py=(시작,끝) 팬(-1~1), ease, gain(줌 배수), shake(흔들림 세기)."""
import os
import re

MOTIONS = {
    "push":    {"z": (0.0, 1.0), "px": (0, 0), "py": (0, 0), "ease": "smooth", "gain": 1.0},      # 천천히 다가감 (설명·서사)
    "push_fast": {"z": (0.0, 1.0), "px": (0, 0), "py": (-0.3, 0), "ease": "out", "gain": 1.7},    # 빠르게 다가감 (훅·강조)
    "reveal":  {"z": (1.0, 0.0), "px": (0, 0), "py": (0, 0), "ease": "out", "gain": 1.6},        # 바짝 붙었다가 뒤로 빠지며 전체 공개 (반전·결론·시작)
    "pull":    {"z": (1.0, 0.0), "px": (0, 0), "py": (0, 0), "ease": "smooth", "gain": 1.0},     # 천천히 멀어짐
    "pan_lr":  {"z": (0.8, 0.8), "px": (-1, 1), "py": (0, 0), "ease": "linear", "gain": 1.0},   # 좌→우 (넓은 풍경·이동·국경)
    "pan_rl":  {"z": (0.8, 0.8), "px": (1, -1), "py": (0, 0), "ease": "linear", "gain": 1.0},
    "tilt_up": {"z": (0.7, 0.7), "px": (0, 0), "py": (1, -1), "ease": "smooth", "gain": 1.0},    # 아래→위 (높은 것·탑·산·성장)
    "tilt_down": {"z": (0.7, 0.7), "px": (0, 0), "py": (-1, 1), "ease": "smooth", "gain": 1.0},  # 위→아래 (깊이·몰락·침몰)
    "punch":   {"z": (0.0, 1.0), "px": (0, 0), "py": (0, 0), "ease": "punch", "gain": 1.9},      # 순식간에 확 확대 후 유지 (숫자·충격 포인트)
    "drift":   {"z": (0.3, 0.9), "px": (-0.7, 0.7), "py": (0.5, -0.5), "ease": "smooth", "gain": 1.0},   # 대각선으로 천천히 (미스터리·긴장)
    "handheld": {"z": (0.4, 1.0), "px": (0, 0), "py": (0, 0), "ease": "smooth", "gain": 1.2, "shake": 0.05},   # 미세 흔들림 + 접근 (전쟁·충돌·긴박)
}

RULES = [   # (키워드 정규식, 무빙 후보) 위에서부터 먼저 맞는 것
    (r"전쟁|전투|침공|폭격|충돌|공격|함대|포격|학살|반란|쿠데타|봉쇄|상륙", ["push_fast", "push"]),   # 흔들림(handheld)은 시청자가 어지러워해서 쓰지 않음
    (r"\d{2,}|[백천만억]\s?(명|개|척|달러|원|km|킬로)|사망|폭발|단\s?\d|최초|최대|최고|기록|처음", ["punch", "push_fast"]),
    (r"하지만|그런데|사실|알고\s?보니|반전|그러나|뜻밖|놀랍게도|충격", ["reveal", "punch"]),
    (r"국경|영토|해협|섬|바다|대륙|사막|평원|강|호수|제도|열도|거리|이동|건너|횡단|넓", ["pan_lr", "pan_rl", "drift"]),
    (r"산|탑|건물|성벽|타워|높이|솟|정상|절벽|고원|성장|올라", ["tilt_up", "push"]),
    (r"침몰|가라앉|몰락|추락|무너|사라|멸종|깊|바닥|패배|항복", ["tilt_down", "pull"]),
    (r"비밀|수수께끼|미스터리|몰래|정체|숨|의문|왜", ["drift", "push"]),
]


def _pick(text, k, n, dur, prev):
    if k == 0:
        cands = ["push_fast", "reveal"]                       # 시작: 훅 — 확 다가가거나 전체 공개
    elif k == n - 1:
        cands = ["pull", "reveal", "push"]                    # 끝: 천천히 물러나며 마무리
    else:
        cands = None
        for pat, c in RULES:
            if re.search(pat, text):
                cands = c; break
        cands = cands or ["push", "pan_lr", "drift", "pan_rl", "pull"]
    if dur < 2.2:
        cands = [c for c in cands if c not in ("pan_lr", "pan_rl", "drift", "tilt_up", "tilt_down")] or ["push_fast"]   # 짧은 장면은 큰 이동 대신 즉각적인 무빙
    elif dur > 6.5:
        cands = [c for c in cands if c not in ("punch", "push_fast")] or ["push", "drift"]      # 긴 장면에 펀치는 어색 → 느린 무빙
    for c in cands:
        if c != prev:
            return c
    return "push" if prev != "push" else "drift"


def plan(scene_texts, durations):
    """장면별 모션 dict 리스트. 같은 모션이 연속되지 않게 한다."""
    n = len(scene_texts)
    out, prev = [], None
    for k, (t, d) in enumerate(zip(scene_texts, durations)):
        name = _pick(str(t or ""), k, n, float(d), prev)
        out.append(dict(MOTIONS[name], name=name))
        prev = name
    return out


def smart():
    return (os.environ.get("CAMERA") or "smart").strip().lower() != "classic"


def ease(kind, p):
    p = min(max(p, 0.0), 1.0)
    if kind == "linear":
        return p
    if kind == "out":
        return 1 - (1 - p) ** 3
    if kind == "punch":
        q = min(p / 0.3, 1.0)                 # 처음 30% 안에 끝까지 확대하고 유지
        return 1 - (1 - q) ** 3
    return p * p * (3 - 2 * p)
