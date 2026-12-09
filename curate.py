"""소재 자동 선별 + 대본 점검 + 잘된 영상 플롯 분석 (사람이 하던 '쓸지 말지 결정'과 대본 피드백의 자동화)

  python curate.py --playbook            잘된/저조 영상 대본을 비교해 script_playbook.json(훅·흐름·피할 것·소재 특징) 생성
  python curate.py --score [--cutoff 7]  대기 소재(unverified/verified)를 1~10점으로 채점, 기준 미만은 폐기, 상위 N개는 curate_top 표시
  python curate.py --review [--review-max 10]   대본 완료·영상 미제작(scripted) 소재 대본 점검 (규칙 검사는 토큰 0, 재작성은 최대 N개)
  (여러 개를 함께 지정 가능. 인자 없이 실행하면 셋 다)  --top 10  --dry-run  --force

토큰 절약: 소재는 25개씩 묶어 한 번에 채점. 한도(429)에 걸리면 거기까지 저장하고 멈춤(다시 실행하면 이어서).
폐기는 prev_status 를 남기므로 UI에서 되살릴 수 있다.
"""
import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

from groq import Groq

import generate_script as gs

PLAYBOOK = Path("script_playbook.json")
BATCH = 25
REJ = []      # 이번 실행에서 폐기한 소재 번호
REV = {"rewritten": [], "manual": [], "ok": 0}


# 직접 검수·수정한 대본 142건(narration_original → narration) 비교에서 나온 규칙 (2026-11)
EDIT_RULES = [
    "자료·위키 본문에 없는 숫자·시각·장소·범위를 쓰지 않는다. '~도 금지', '체포' 같은 과장 대신 정확한 표현(예: 밤 12시 이후 클럽 춤 금지)",
    "분량은 소재에 맞게 유연하게: 할 말이 적으면 핵심만 짧게(몇 문장)·알차면 1분 안팎까지. 같은 말을 되풀이하는 문장과 장식 문장은 뺀다",
    "첫 문장은 '~알고 계셨나요?' 같은 빈 질문보다 구체적인 사실·숫자·대비를 단정형으로 시작한다 (질문은 구체적 상황을 물을 때만)",
    "'전해지는 이야기에 따르면', '묘사되곤 합니다', '~하는 경우가 있습니다' 같은 전언·모호체를 쓰지 않는다",
    "소재와 무관한 나라·사례를 끼워 넣지 않는다 (예: 프랑스 레베 소재에 캐나다 새해 행사)",
    "귀족·신하·특정 집단을 '국민'·'모두'로 일반화하지 않는다. 일부를 전체로 말하지 않는다",
    "마지막 문장은 첫 문장의 궁금증에 답하거나 구체적 여운으로 끝낸다 (감상문 같은 마무리 금지)",
    "전개는 획일적이지 않게, 소재의 감정(경외·분노·통쾌·불안·웃음 등)에 맞춰 고른다. 알찬 소재는 궁금증을 두세 번 열고 하나씩 풀며, 핵심 답을 앞에서 한꺼번에 설명하지 않는다",
]


def load_playbook():
    try:
        return json.loads(PLAYBOOK.read_text(encoding="utf-8"))
    except Exception:
        return {}


def playbook_text(kind="script"):
    """대본/재작성 프롬프트에 붙일 문장. 없으면 빈 문자열"""
    pb = load_playbook()
    lines = [f"- 직접 수정 패턴: {x}" for x in EDIT_RULES]
    for key, label in (("hook", "첫 문장(훅) 패턴"), ("flow", "전개 흐름"), ("avoid", "피할 것")):
        for x in (pb.get(key) or [])[:3]:
            lines.append(f"- {label}: {x}")
    if not lines:
        return ""
    return ("\n\n[직접 검수·수정한 대본 142건과 조회수·시청률이 높았던 영상에서 뽑은 규칙 — 참고용입니다. "
            "다른 영상의 문장을 그대로 쓰지 말고 사실은 주어진 자료에서만 가져오세요]\n" + "\n".join(lines))


def _json_from(text):
    m = re.search(r"[\[{].*[\]}]", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def _stats_rows(db):
    """최신 yt_stats 스냅샷에서 직접 만든 영상의 성과 + 대본"""
    try:
        snaps = json.loads(Path("yt_stats.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    best = {}
    for snap in snaps if isinstance(snaps, list) else [snaps]:
        for v in snap.get("videos", []):
            if v.get("kind") == "short" and v.get("own") and isinstance(v.get("idx"), int):
                cur = best.get(v["idx"])
                if not cur or v.get("views", 0) >= cur.get("views", 0):
                    best[v["idx"]] = v
    rows = []
    for idx, v in best.items():
        if idx >= len(db) or not db[idx].get("narration"):
            continue
        views, pct, subs = v.get("views", 0), v.get("averageViewPercentage", 0) or 0, v.get("subscribersGained", 0) or 0
        rows.append({"idx": idx, "score": views * pct / 100 + 30 * subs, "views": views, "pct": pct,
                     "title": v.get("title", ""), "narration": db[idx]["narration"],
                     "reviewed": db[idx].get("fact_risk") == "user-reviewed"})
    rows.sort(key=lambda r: -r["score"])
    return rows


def build_playbook(client, models, db):
    rows = _stats_rows(db)
    if len(rows) < 8:
        print(f"[플레이북] 성과 데이터가 부족합니다 ({len(rows)}개)")
        return {}
    top, bottom = rows[:6], rows[-6:]
    def fmt(rs):
        return "\n".join(f"- [{r['views']}회, 평균시청 {r['pct']:.0f}%{', 직접검수' if r['reviewed'] else ''}] {r['title']}\n  {r['narration'][:380]}" for r in rs)
    prompt = f"""한국어 유튜브 쇼츠 채널의 영상 성과 비교입니다. 잘된 영상과 저조한 영상의 대본 차이를 분석해 앞으로 대본을 쓸 때 지킬 규칙을 뽑으세요.
시청층은 주로 20~40대 남성이며 전쟁·군사·영토·역사·금지/처벌·돈 소재에 반응이 좋습니다.

[잘된 영상]
{fmt(top)}

[저조한 영상]
{fmt(bottom)}

JSON만 출력: {{"hook": ["첫 문장 패턴 3개 이내(구체적 예시 구조)"], "flow": ["전개 흐름 규칙 3~4개 (몇 번째 문장에 무엇을)"], "avoid": ["저조한 영상에 공통으로 보이는 약점 3개"], "topic": ["잘된 소재의 공통 특징 3개"]}}
각 항목은 한 문장, 60자 이내."""
    out = gs.ask_models(client, models, "당신은 유튜브 쇼츠 대본 분석가입니다. JSON만 출력합니다.", prompt, 1500, 2,
                        lambda t: _json_from(t) if isinstance(_json_from(t), dict) else None)
    if not out:
        print("[플레이북] 생성 실패 (모델 한도일 수 있음)")
        return {}
    out["based_on"] = {"top": [r["idx"] for r in top], "bottom": [r["idx"] for r in bottom]}
    PLAYBOOK.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[플레이북] 저장:", json.dumps({k: out[k] for k in ("hook", "flow", "avoid", "topic") if k in out}, ensure_ascii=False)[:600])
    return out


def _examples(db):
    rows = _stats_rows(db)
    good = [f"{r['title']}" for r in rows[:8]]
    bad = []
    for f in db:
        rr = str(f.get("reject_reason") or "")
        if rr.startswith("UI에서") and not rr.startswith("UI에서 폐기sfd") and f.get("topic"):
            bad.append(f"{f.get('country', '')} - {f['topic']}")
    return good, bad[-10:]


def sync_stats(db):
    """업로드된 영상의 최신 조회수·시청률(yt_stats.json)을 소재에 붙인다 (yt_views, yt_pct) → 점수와 실제 성과를 한 표에서 비교"""
    import topic_class as tc
    S, n = tc._stats(), 0
    for f in db:
        s = S.get(f.get("youtube_id"))
        if s:
            f["yt_views"] = int(float(s.get("views", 0))); f["yt_pct"] = round(float(s.get("averageViewPercentage", 0))); f["yt_sec"] = s.get("sec"); n += 1
    print(f"[동기화] 업로드 영상 {n}개 조회수·시청률 반영")
    return n


def score_topics(client, models, db, cutoff, top_n, force, dry, all_items=False):
    pb = load_playbook()
    good, bad = _examples(db)
    from common import rap_covered
    _cov = rap_covered(db)
    if all_items:      # 전체 점검: 영상 끝난 것·랩 버전이 있는 원본도 점수 채움 (상태는 안 바꿈)
        cand = [i for i, f in enumerate(db) if f.get("status") != "rejected" and not f.get("rap")
                and (force or f.get("curate_score") is None or f.get("rap_score") is None)]
    else:
        cand = [i for i, f in enumerate(db) if f.get("status") in ("unverified", "verified", "scripted")
                and not f.get("rap") and i not in _cov
                and not f.get("curate_keep") and (force or f.get("curate_score") is None or f.get("rap_score") is None)]
    print(f"[선별] 채점 대상 {len(cand)}개 (기준 {cutoff}점 미만 폐기)")
    traits = "\n".join("- " + x for x in (pb.get("topic") or []))
    stop = False
    for b in range(0, len(cand), BATCH):
        chunk = cand[b:b + BATCH]
        lines = "\n".join(f"{i}. {db[i].get('country', '')} | {db[i].get('topic', '')} | {str(db[i].get('hook', ''))[:70]}" for i in chunk)
        prompt = f"""쇼츠 소재 후보를 채점하세요. 시청층: 20~40대 남성, 전쟁·군사·영토·권력·돈·금지/처벌·역사 반전에 반응. 목표는 첫 3초에 멈춰 세우고 끝까지 보게 하는 소재입니다.
채점 기준(10점 만점, 2026-11 채널 데이터 분석 반영): 전쟁·분쟁·제국·영토·사기·"황당한 사건" 소재면 가산(이 계열 조회 중앙값이 다른 소재의 50배 이상), 제목에 숫자·규모(몇 년/몇 명/몇 달러)를 넣을 수 있으면 가산, 35~50초에 끝낼 수 있는 단일 사건이면 가산, 음식·명절·의례·풍습·춤·옷 소개는 큰 폭 감점. 2026-12 최근 88편 분석 추가 가중: 미국·영국·일본·프랑스·독일·러시아·중국 등 널리 아는 나라·세력이 나오면 가산(제목에 대국 이름이 있으면 조회 중앙값 567 vs 184), 축제·관습·음식·언어 소개처럼 한 가지 사건이 아닌 소재는 추가 감점, 대본 약 300~350자(40초 안팎)에 끝낼 수 있어야 가산. 그리고 첫 문장에 구체적 숫자·대비·걸린 것(목숨/돈/영토/처벌)을 넣을 수 있는가 / 장면이 눈에 그려지는가 / 사실 확인이 되는가 / 평범한 의례·축제·음식 소개나 국가 일반화는 감점.
{traits}
[잘된 영상 제목] {' / '.join(good)}
[직접 버린 소재 예] {' / '.join(bad)}

[후보]
{lines}

각 후보에 점수 2개: s=일반 쇼츠 점수, r=랩 쇼츠 적합도(1~10: 사건의 기승전결·반전이 뚜렷하고 숫자·대비·반복 구절이 리듬에 실리며 한 문장씩 끊어 랩으로 읽기 좋은가. 설명형·풍습 소개는 낮게)
JSON 배열만 출력: [{{"i": 번호, "s": 1~10 정수, "r": 1~10 정수, "why": "20자 이내 이유"}}] (모든 후보를 빠짐없이)"""
        res = gs.ask_models(client, models, "당신은 유튜브 쇼츠 소재 선별 담당입니다. JSON만 출력합니다.", prompt, 2500, 2,
                            lambda t: _json_from(t) if isinstance(_json_from(t), list) else None)
        if not res:
            print(f"[선별] 모델 한도/실패 → {b}번째 묶음에서 중단 (지금까지 결과는 저장, 다시 실행하면 이어서)")
            stop = True
            break
        got = 0
        for r in res:
            try:
                i, s = int(r["i"]), int(r["s"])
            except Exception:
                continue
            if i not in chunk:
                continue
            if force or db[i].get("curate_score") is None:
                db[i]["curate_score"] = max(1, min(10, s))
                db[i]["curate_why"] = str(r.get("why", ""))[:40]
            try:
                db[i]["rap_score"] = max(1, min(10, int(r["r"])))
            except Exception:
                pass
            got += 1
        print(f"  묶음 {b // BATCH + 1}: {got}/{len(chunk)}개 채점")
    rejected = 0
    scored = [i for i in cand if db[i].get("curate_score") is not None]
    for i in scored:
        f = db[i]
        if f["status"] in ("unverified", "verified") and f["curate_score"] < cutoff and not dry and not f.get("curate_keep") and i not in _cov:
            f["prev_status"] = f["status"]
            f["status"] = "rejected"
            f["reject_reason"] = f"자동 선별 {f['curate_score']}점: {f.get('curate_why', '')}"
            rejected += 1
            REJ.append(i)
    alive = sorted([i for i, f in enumerate(db) if f.get("status") in ("unverified", "verified", "scripted")
                    and not f.get("rap") and i not in _cov
                    and f.get("curate_score") is not None], key=lambda i: -db[i]["curate_score"])
    for i_, f in enumerate(db):       # 이미 영상이 끝났거나 폐기된 소재(랩 버전이 올라간 원본 포함)의 상위 표시는 지운다
        if f.get("curate_top") and (f.get("status") not in ("unverified", "verified", "scripted") or f.get("rap") or i_ in _cov):
            f["curate_top"] = False
    for rank, i in enumerate(alive):
        db[i]["curate_top"] = rank < top_n
    print(f"[선별] 폐기 {rejected}개 · 남은 소재 {len(alive)}개 · 상위 {min(top_n, len(alive))}개 표시")
    for i in alive[:top_n]:
        print(f"   {i:4d} [{db[i]['curate_score']}점] {db[i].get('country', '')} - {db[i].get('topic', '')}  ({db[i].get('curate_why', '')})")
    return stop


FIT_KW = re.compile(r"전쟁|전투|침공|분쟁|영토|영유권|제국|함대|해군|군사|사기|쿠데타|학살|독립|혁명|처벌|세금|달러|밀수|암살|국경|해협|조약|협정|폭동|반란|스파이|독재|식민|무역")
SOFT_KW = re.compile(r"음식|요리|차 |커피|축제|명절|의식|전통|결혼|인사|풍습|식사|빵|사탕|예절|의상|춤|노래|악기|애도|예배|제물|직물")


def prune_old(db, cutoff, dry):
    """영상·업로드 전인 대기 소재(verified/scripted) 중 조건 미달을 폐기(prev_status 보존 → UI에서 되살리기 가능).
    조건: 점수 cutoff 미만이면서 분쟁·사건 키워드가 없음, 또는 풍습·음식류인데 점수 6 미만."""
    out = []
    for i, f in enumerate(db):
        if f.get("status") not in ("verified", "scripted") or f.get("youtube_id") or f.get("video_path") or f.get("rap") or f.get("curate_keep"):
            continue
        sc = f.get("curate_score")
        if sc is None:
            continue
        t = f"{f.get('topic', '')} {f.get('hook', '')}"
        fit, soft = bool(FIT_KW.search(t)), bool(SOFT_KW.search(str(f.get("topic", ""))))
        if (sc < cutoff and not fit) or (soft and not fit and sc < 6):
            out.append(i)
            if not dry:
                f["prev_status"] = f["status"]
                f["status"] = "rejected"
                f["reject_reason"] = f"자동 정리 {sc}점: 분쟁·사건·숫자 조건 미달(채널 분석 2026-11)"
    print(f"[정리] 폐기{' 예정' if dry else ''} {len(out)}개")
    return out


def review_scripts(client, models, db, review_max, dry):
    """대본 완료·영상 미제작(scripted) 소재: 규칙 검사(토큰 0) → 문제 있는 것만 재작성(최대 review_max개, 소재 점수 높은 순)"""
    ids = [i for i, f in enumerate(db) if f.get("status") == "scripted" and f.get("narration")]
    flagged = []
    for i in ids:
        issues, _, _ = gs.check_hook(db[i]["narration"])
        if issues:
            flagged.append((i, issues))
    print(f"[대본점검] 대상 {len(ids)}개 · 규칙 검사에서 문제 {len(flagged)}개 · 재작성은 최대 {review_max}개")
    flagged.sort(key=lambda x: -(db[x[0]].get("curate_score") or 0))
    fl = {i for i, _ in flagged}
    rest = sorted([i for i in ids if i not in fl and not (db[i].get("hook_check") or {}).get("ground_done")],
                  key=lambda i: -(db[i].get("curate_score") or 0))
    flagged += [(i, []) for i in rest]          # 규칙 검사를 통과한 대본도 위키 본문과 대조(근거 점검)
    done = 0
    for i, issues in flagged:
        f = db[i]
        if done >= review_max or dry or client is None:
            if not issues:
                continue
            f["hook_check"] = {"ok": False, "issues": issues, "rounds": 0, "first": (gs._split_sents(f["narration"]) or [""])[0]}
            f["review_needed"] = True
            REV["manual"].append(i)
            continue
        done += 1
        print(f"  {i} {f.get('country', '')}: " + " / ".join(issues))
        try:
            f["narration"] = gs.refine_script(client, models, f, f["narration"])
            f.setdefault("hook_check", {})["ground_done"] = True
            f["status"] = "scripted"
            (REV["rewritten"] if not f.get("review_needed") else REV["manual"]).append(i)
        except Exception as e:
            print("   재작성 실패:", type(e).__name__, e)
    ok = sum(1 for i in ids if not db[i].get("review_needed"))
    REV["ok"] = ok
    print(f"[대본점검] 통과 {ok}개 · 수동 검수 필요 {len(ids) - ok}개")


def notify(db, a):
    """결과 요약을 디스코드로 (DISCORD_WEBHOOK_URL 이 있을 때)"""
    url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if not url:
        print("DISCORD_WEBHOOK_URL 없음 → 알림 생략")
        return
    from notify_discord import post_long
    def t(i):
        return f"`{i}` {db[i].get('country', '')} — {' '.join(str(db[i].get('topic') or '').split())[:50]}"
    L = [f"🧹 **소재 선별·대본 점검 결과**{' (미리보기, 변경 없음)' if a.dry_run else ''}"]
    pb = load_playbook()
    if pb and a.playbook:
        L.append("📈 **잘된 영상 플롯 규칙**")
        for k, lab in (("hook", "훅"), ("flow", "흐름"), ("avoid", "피할 것")):
            for x in (pb.get(k) or [])[:3]:
                L.append(f"· {lab}: {x}")
    if a.score:
        alive = sorted([i for i, f in enumerate(db) if f.get("curate_top")], key=lambda i: -(db[i].get("curate_score") or 0))
        L.append(f"⭐ **상위 {len(alive)}개 소재** (기준 {a.cutoff}점, 폐기 {len(REJ)}개)")
        for i in alive[:15]:
            L.append(f"{db[i]['curate_score']}점 {t(i)} · {db[i].get('curate_why', '')}")
        if REJ:
            L.append("🗑 **폐기 예시**")
            for i in REJ[:8]:
                L.append(f"{db[i].get('curate_score')}점 {t(i)} · {db[i].get('curate_why', '')}")
            if len(REJ) > 8:
                L.append(f"… 외 {len(REJ) - 8}개 (사유는 DB reject_reason, 되살리기: prev_status)")
    if a.review:
        L.append(f"📝 **대본 점검**: 통과 {REV['ok']}개 · 다시 쓴 것 {len(REV['rewritten'])}개 · 수동 검수 필요 {len(REV['manual'])}개")
        for i in REV["manual"][:10]:
            iss = (db[i].get("hook_check") or {}).get("issues") or []
            L.append(f"검수 {t(i)} — {'; '.join(iss)[:80]}")
    web = os.environ.get("WEB_UI_URL", "").strip()
    if web:
        L.append(f"👉 {web.rstrip('/')}/?ch=ko")
    post_long(url, "\n".join(L))
    print("디스코드 알림 전송")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--playbook", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--review", action="store_true")
    ap.add_argument("--all", action="store_true", help="영상 끝난 소재 포함 전체에 일반·랩 점수 채우기 (폐기 없음)")
    ap.add_argument("--sync", action="store_true", help="업로드 영상 조회수·시청률만 소재에 반영 (AI 호출 없음)")
    ap.add_argument("--prune", action="store_true", help="조건 미달 오래된 대기 소재 폐기(되살리기 가능)")
    ap.add_argument("--cutoff", type=int, default=7)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--review-max", type=int, default=10)
    ap.add_argument("--force", action="store_true", help="이미 채점한 소재도 다시")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--ok", default="", help="검수 끝난 소재 번호(쉼표). 검수 필요 표시를 풀어 영상 제작 대상으로 돌린다 (예: 631,640)")
    a = ap.parse_args()
    if a.ok.strip():
        db = gs.load_db()
        for x in re.findall(r"\d+", a.ok):
            i = int(x)
            if 0 <= i < len(db):
                db[i]["review_ok"] = True
                db[i].pop("review_needed", None)
                print(f"검수 완료 처리: {i} {db[i].get('country', '')}")
        gs.save_db(db)
        return
    if a.sync:
        db = gs.load_db(); sync_stats(db); gs.save_db(db); return
    if a.prune:
        db = gs.load_db()
        ids = prune_old(db, a.cutoff, a.dry_run)
        for i in ids[:60]:
            print(f"  {i} [{db[i].get('curate_score')}점] {db[i].get('country','')} - {str(db[i].get('topic',''))[:40]}")
        if not a.dry_run:
            gs.save_db(db)
        return
    if not (a.playbook or a.score or a.review):
        a.playbook = a.score = a.review = True
    db = gs.load_db()
    if Path("facts_db.json").exists() and not a.dry_run:
        shutil.copy("facts_db.json", "facts_db.json.bak")
    key = os.getenv("GROQ_API_KEY")
    client = Groq(api_key=key, timeout=90.0) if key else None
    models = gs.pick_models(client, None) if client else []
    if not client and (a.playbook or a.score):
        sys.exit("GROQ_API_KEY 가 없습니다 (채점·플레이북은 AI 호출이 필요합니다)")
    sync_stats(db)
    try:
        if a.playbook:
            build_playbook(client, models, db)
        stop = score_topics(client, models, db, a.cutoff, a.top, a.force, a.dry_run, a.all) if a.score else False
        if a.review:
            review_scripts(client, models if not stop else [], db, a.review_max, a.dry_run or stop and False)
    finally:
        if not a.dry_run:
            gs.save_db(db)
    try:
        notify(db, a)
    except Exception as e:
        print("알림 실패:", type(e).__name__, e)


if __name__ == "__main__":
    main()
