# -*- coding: utf-8 -*-
"""X·인스타 반자동 게시 키트: 문안(.md) + 올릴 영상(.mp4)을 만든다.
 사용: python sns_kit.py --shorts 1074,1075 --longform 28 --clip 75 --out sns_kit
 영상: 쇼츠 = 파이프라인 실행 산출물(culture-shorts-videos, 14일 보관)에서 찾음, 롱폼 = 'longform' 산출물의 앞부분(--clip 초)을 잘라 하이라이트로 사용
 올리는 방식(결정): 영상 본문 + 유튜브 링크는 '첫 답글'(X) / '프로필 링크 안내'(인스타)
"""
import argparse, json, os, re, shutil, subprocess, sys, glob, tempfile
HANDLE = "@gonmauY"


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def first_sentence(t):
    s = re.split(r"(?<=[.!?])\s+", (t or "").strip())
    return s[0] if s else ""


def tags(i, n):
    h = i.get("hashtags") or []
    if isinstance(h, str):
        try: h = json.loads(h.replace("'", '"'))
        except Exception: h = re.findall(r"[가-힣A-Za-z0-9]+", h)
    return " ".join("#" + x.lstrip("#") for x in h[:n])


def x_len(t):   # X 가중 글자수: 한글·CJK 2, 그 외 1 (URL 23)
    t = re.sub(r"https?://\S+", "x" * 23, t)
    return sum(2 if ord(c) > 0x2E80 else 1 for c in t)


def find_short_video(idx, work):
    pat = f"{idx}_*.mp4"
    hit = glob.glob(os.path.join(work, "**", pat), recursive=True)
    if hit: return hit[0]
    ids = sh(["gh", "run", "list", "-w", "culture-shorts-pipeline.yml", "-s", "success", "-L", "30", "--json", "databaseId", "-q", ".[].databaseId"]).stdout.split()
    for rid in ids:
        d = os.path.join(work, f"run{rid}")
        if not os.path.isdir(d):
            sh(["gh", "run", "download", rid, "-n", "culture-shorts-videos", "-D", d])
        hit = glob.glob(os.path.join(d, "**", pat), recursive=True)
        if hit: return hit[0]
    return None


def short_kit(idx, out, work):
    f = json.load(open("facts_db.json", encoding="utf-8"))[idx]
    yid = f.get("youtube_id")
    if not yid: return f"## 쇼츠 {idx}\n(유튜브 업로드 기록 없음 — 건너뜀)\n"
    url = f"https://www.youtube.com/shorts/{yid}"
    title = f"{f.get('title_line1','')} {f.get('title_line2','')}".strip()
    hook = first_sentence(f.get("narration") or f.get("hook"))
    post = f"{hook}\n\n{tags(f,2)}".strip()
    if x_len(post) > 270: post = f"{title}\n\n{tags(f,2)}".strip()
    reply = f"전체 이야기는 유튜브에서 ▶ {url}"
    ig = f"{hook}\n\n전체 영상은 프로필 링크의 유튜브 {HANDLE} 에서 볼 수 있어요.\n\n{tags(f,5)}"
    v = find_short_video(idx, work); vname = ""
    if v:
        vname = f"short_{idx}.mp4"; shutil.copy(v, os.path.join(out, vname))
    return (f"## 쇼츠 {idx} — {title}\n영상 파일: {vname or '못 찾음(보관 14일 지남) — 유튜브 스튜디오에서 다운로드'}\n"
            f"유튜브: {url}\n\n### X 본문 (영상 첨부) — 글자수 {x_len(post)}/280\n```\n{post}\n```\n"
            f"### X 첫 답글 (링크)\n```\n{reply}\n```\n### 인스타 릴스 캡션\n```\n{ig}\n```\n")


def longform_kit(lid, out, work, clip):
    d = json.load(open("longform_db.json", encoding="utf-8"))
    r = next(x for x in d if str(x["id"]) == str(lid))
    yid = r.get("youtube_id"); url = f"https://www.youtube.com/watch?v={yid}"
    title = r["title"]; mins = round(float(r.get("duration_sec") or 0) / 60)
    intro = " ".join(re.split(r"(?<=[.!?])\s+", r.get("description", ""))[:2])
    post = f"{title}\n\n{intro}".strip()
    while x_len(post) > 270 and " " in post: post = post.rsplit(" ", 1)[0]
    reply = f"전체 영상({mins}분) ▶ {url}"
    ig = f"{title}\n\n{intro}\n\n전체 영상은 프로필 링크의 유튜브 {HANDLE} 에서 볼 수 있어요."
    vname = ""
    src = glob.glob(os.path.join(work, "**", r.get("video", "x.mp4")), recursive=True)
    if not src:
        for rid in sh(["gh", "run", "list", "-w", "culture-longform.yml", "-s", "success", "-L", "15", "--json", "databaseId", "-q", ".[].databaseId"]).stdout.split():
            d2 = os.path.join(work, f"lf{rid}"); sh(["gh", "run", "download", rid, "-n", "longform", "-D", d2])
            src = glob.glob(os.path.join(d2, "**", r.get("video", "x.mp4")), recursive=True)
            if src: break
    if src:
        vname = f"longform_{lid}_clip.mp4"
        sh(["ffmpeg", "-y", "-i", src[0], "-t", str(clip), "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-movflags", "+faststart", os.path.join(out, vname)])
    return (f"## 롱폼 {lid} — {title}\n영상 파일: {vname or '못 찾음 — 유튜브 스튜디오에서 다운로드'} (앞 {clip}초 하이라이트)\n유튜브: {url}\n\n"
            f"### X 본문 (영상 첨부) — 글자수 {x_len(post)}/280\n```\n{post}\n```\n### X 첫 답글 (링크)\n```\n{reply}\n```\n### 인스타 릴스 캡션\n```\n{ig}\n```\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--shorts", default=""); ap.add_argument("--longform", default="")
    ap.add_argument("--clip", type=int, default=75); ap.add_argument("--out", default="sns_kit")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True); work = tempfile.mkdtemp()
    md = ["# SNS 게시 키트 (반자동)\n순서: ① 영상 올리고 본문 붙여넣기 ② 올린 글에 '첫 답글'로 링크 ③ 인스타는 릴스 + 캡션, 프로필 링크에 유튜브 채널\n"]
    for s in [x for x in a.shorts.split(",") if x.strip()]: md.append(short_kit(int(s), a.out, work))
    for s in [x for x in a.longform.split(",") if x.strip()]: md.append(longform_kit(s.strip(), a.out, work, a.clip))
    open(os.path.join(a.out, "kit.md"), "w", encoding="utf-8").write("\n".join(md))
    print("\n".join(md))
