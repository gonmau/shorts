# -*- coding: utf-8 -*-
"""자동 승인 모드: 사람이 하던 '검수 보류 풀기 / 대본 고치기 / 폐기'를 자동으로 처리한다 (환경변수 AUTO_RESOLVE=off 면 건너뜀).

1) 랩 초안 정리: 같은 원본(rap_of)에서 여러 번 실행해 남은 미완성 복제 초안은 가장 최근 것 하나만 남기고 폐기
2) 검수 보류(review_needed) 처리
   - 지적이 구조·훅 길이뿐(사실 오류 아님) → 그대로 승인
   - 사실 근거 지적이 1~3개이고 첫 문장(훅)이 아님 → 그 문장만 삭제 후 재검사, 통과하면 승인
   - 첫 문장이 지적됐거나, 제목 약속 불이행이거나, 지적 4개 이상, 삭제 후 너무 짧음 → 대본을 새로 쓰게 되돌림(최대 2회), 그래도 안 되면 폐기
3) 영상 제작이 3번 연속 실패한 소재 → 폐기 (이미지 누락 등으로 자리만 차지하는 일 방지)
폐기는 prev_status 를 남겨 UI에서 되살릴 수 있다. 결과는 디스코드로 요약."""
import os
import re
import sys

from common import load_db, save_db
import generate_script as gs

MAX_REGEN = 2
MAX_RENDER_FAIL = 3
MIN_CHARS = 300
RESET_KEYS = ("hook_check", "review_needed", "review_ok", "highlights", "title_line1", "title_line2", "image_queries", "narration_original",
              "audio_path_v2", "status_tts_v2", "timing_path_v2", "infographic", "hashtags", "ai_prompts", "ai_prompts_done")


def _reject(f, why):
    f["prev_status"] = f.get("status")
    f["status"] = "rejected"
    f["reject_reason"] = f"자동 정리: {why}"


def rap_drafts(db, log):
    """같은 원본의 미완성 랩 복제 초안은 최신 1개만 남긴다 (영상이 있거나 업로드된 복제는 건드리지 않음)."""
    by = {}
    for i, f in enumerate(db):
        if f.get("rap") and f.get("rap_of") is not None and f.get("status") != "rejected":
            by.setdefault(f["rap_of"], []).append(i)
    for src, ids in by.items():
        done = [i for i in ids if db[i].get("youtube_id") or db[i].get("video_path_v6") or db[i].get("status_v6") == "video_done"]
        drafts = [i for i in ids if i not in done]
        keep = [] if done else drafts[-1:]          # 완성본이 이미 있으면 초안은 전부 정리, 없으면 최신 초안 1개만 남김
        for i in drafts:
            if i not in keep:
                _reject(db[i], f"랩 초안 중복(원본 {src}) — 다시 만들려면 culture-rap 을 새로 실행")
                log.append(("랩초안폐기", i))


def _regen_or_reject(i, f, why, log):
    n = int(f.get("resolve_n") or 0)
    if n >= MAX_REGEN:
        _reject(f, f"{why} — 새로 써도 점검 미통과({n}회)")
        log.append(("폐기", i, why))
        return
    f["prev_narration"] = f.pop("narration", "")
    f["status"] = "verified"
    f["resolve_n"] = n + 1
    for k in RESET_KEYS:
        f.pop(k, None)
    log.append(("재작성", i, why))


def resolve_holds(db, log):
    for i, f in enumerate(db):
        if f.get("rap") or f.get("status") != "scripted" or not f.get("review_needed") or f.get("review_ok"):
            continue
        iss = list((f.get("hook_check") or {}).get("issues") or [])
        nums = sorted({int(m.group(1)) for x in iss for m in [re.search(r"(\d+)번 문장", x)] if m})
        promise = any("제목·썸네일" in x for x in iss)
        if promise:
            _regen_or_reject(i, f, "제목이 약속한 내용과 대본이 다름", log); continue
        if 1 in nums:
            _regen_or_reject(i, f, "첫 문장(훅)의 근거 문제", log); continue
        if len(nums) >= 4:
            _regen_or_reject(i, f, f"사실 근거 지적 {len(nums)}건", log); continue
        text = f.get("narration", "")
        if nums:
            ss = gs._split_sents(text)
            keep = [s for k, s in enumerate(ss, 1) if k not in nums]
            new = " ".join(keep)
            probs, n, _ = gs.check_hook(new)
            if len(keep) < 4 or len(new) < MIN_CHARS or probs or not gs.validate_narration(new)[0]:
                _regen_or_reject(i, f, f"문장 {nums} 삭제 후 대본이 부족/불량", log); continue
            f.setdefault("narration_before_fix", text)
            f["narration"] = new
            for k in ("audio_path_v2", "status_tts_v2", "timing_path_v2", "infographic"):
                f.pop(k, None)
            f["hook_check"] = {"ok": True, "issues": [], "fixed": f"문장 {nums} 삭제(근거 없음 지적)", "ground_done": True}
            log.append(("문장삭제·승인", i, nums))
        else:
            f["hook_check"] = {**(f.get("hook_check") or {}), "ok": True, "auto_ok": "구조 지적만 있어 승인", "ground_done": True}
            log.append(("승인", i, "구조 지적만"))
        f.pop("review_needed", None)
        f["review_ok"] = True


def render_fails(db, log):
    for i, f in enumerate(db):
        if f.get("status") in ("scripted", "tts_done") and not f.get("rap") and int(f.get("render_fail") or 0) >= MAX_RENDER_FAIL:
            _reject(f, f"영상 제작 {f['render_fail']}회 연속 실패: {str(f.get('render_fail_why', ''))[:80]}")
            log.append(("제작실패폐기", i, str(f.get("render_fail_why", ""))[:60]))


def main():
    if os.environ.get("AUTO_RESOLVE", "on").lower() in ("off", "0", "false"):
        print("AUTO_RESOLVE=off → 자동 정리 건너뜀")
        return
    db = load_db()
    log = []
    rap_drafts(db, log)
    resolve_holds(db, log)
    render_fails(db, log)
    if log:
        save_db(db)
    L = [f"🧹 **자동 정리** {len(log)}건"] + [f"· {' '.join(map(str, x))}" for x in log[:20]]
    print("\n".join(L) if log else "자동 정리할 항목 없음")
    url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if url and log:
        try:
            from notify_discord import post_long
            post_long(url, "\n".join(L))
        except Exception as e:
            print("디스코드 전송 실패:", type(e).__name__)


if __name__ == "__main__":
    main()
