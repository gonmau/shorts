# -*- coding: utf-8 -*-
"""랩 버전으로 만들 원본 소재를 자동으로 고른다 (번호를 안 줬을 때). 마지막 줄에 번호만 출력한다.
기준: 대본(narration)이 있고, 폐기/보류가 아니고, 랩 복제가 아직 없는 원본 중 랩 점수 > 일반 점수 > 조회수 순."""
import sys
import generate_script as gs


def pick(db):
    has_rap = {f.get("rap_of") for f in db if f.get("rap") and f.get("rap_of") is not None and f.get("status") != "rejected"}
    best = None
    for i, f in enumerate(db):
        if f.get("rap") or f.get("status") == "rejected" or i in has_rap or not str(f.get("narration") or "").strip():
            continue
        if f.get("review_needed") and not f.get("review_ok"):
            continue
        n = len(str(f.get("narration")))
        if n < 150 or n > 900:      # 너무 짧거나 길면 랩 가사로 옮기기 어렵다
            continue
        key = (f.get("rap_score") or 0, f.get("curate_score") or 0, f.get("yt_views") or 0)
        if key[0] == 0 and key[1] == 0:
            continue
        if best is None or key > best[0]:
            best = (key, i)
    return best


if __name__ == "__main__":
    b = pick(gs.load_db())
    if not b:
        sys.exit("랩으로 만들 후보가 없습니다 (점수가 매겨진 소재가 필요: culture-curate 의 all_items)")
    f = gs.load_db()[b[1]]
    print(f"[자동 선택] {b[1]} {f.get('title_line1', '')} (랩 {b[0][0]} · 일반 {b[0][1]})", file=sys.stderr)
    print(b[1])
