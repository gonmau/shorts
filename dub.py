# -*- coding: utf-8 -*-
"""잘된 쇼츠를 독일어·노르웨이어·네덜란드어로 더빙할 파일을 만든다 (유튜브 '다중 언어 오디오'용).

  python dub.py --top 10                 업로드된 쇼츠 중 조회수 상위 10개 (랩 버전 제외)
  python dub.py --indexes 79,296         번호 지정
  python dub.py --langs de,no,nl --min-views 0

결과 (dub_out/):  <번호>_<언어>.mp3  (원본 영상 길이에 맞춰 속도 조정)  +  dub_out/README.md (번역된 제목·설명, 올리는 순서)
유튜브 Studio 에서 직접 올려야 합니다 (오디오 트랙 업로드 API 가 없음): 영상 > 자막 > 언어 추가 > 오디오 업로드, 제목 및 설명에 번역 붙여넣기.
주의: 영상에 박힌 한글 자막·인포그래픽은 그대로 남습니다 (소리만 바뀜)."""
import argparse, asyncio, json, os, re, subprocess, sys
from pathlib import Path

LANGS = {"de": ("독일어", "German", "de-DE-ConradNeural", "de"), "no": ("노르웨이어", "Norwegian (Bokmål)", "nb-NO-FinnNeural", "no"), "nl": ("네덜란드어", "Dutch", "nl-NL-MaartenNeural", "nl")}
OUT = Path("dub_out")


def dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


async def _edge(text, voice, out):
    import edge_tts
    c = edge_tts.Communicate(text, voice); n = 0
    with open(out, "wb") as f:
        async for ch in c.stream():
            if ch["type"] == "audio": f.write(ch["data"]); n += len(ch["data"])
    if n < 1000: raise RuntimeError("빈 오디오")


def synth(text, lang, out):
    """Edge TTS → 실패 시 gTTS"""
    voice = LANGS[lang][2]
    try:
        asyncio.run(asyncio.wait_for(_edge(text, voice, out), 90)); return "edge"
    except Exception as e:
        print(f"    Edge 실패({type(e).__name__}: {str(e)[:60]}) → gTTS")
    from gtts import gTTS
    gTTS(text, lang=LANGS[lang][3]).save(str(out)); return "gtts"


def fit(src, dst, target):
    """길이를 target 초에 맞춘다 (속도 0.85~1.35배, 그 밖이면 가능한 만큼만 + 경고). 돌려주는 값: (최종 길이, 배속)"""
    d = dur(src); r = max(.85, min(1.35, d / target)) if target else 1.0
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-filter:a", f"atempo={r:.4f}", "-c:a", "libmp3lame", "-b:a", "128k", str(dst)], check=True)
    return dur(dst), r


def translate(client, models, f, langs, target):
    import generate_script as gs, curate
    title = (f.get("title_line1", "") + " " + f.get("title_line2", "")).strip()
    names = ", ".join(f"{k}={LANGS[k][1]}" for k in langs)
    words = int(target * 2.3)       # 말하는 속도 약 2.3단어/초 (게르만어 기준 대략)
    prompt = f"""한국어 유튜브 쇼츠 대본을 번역하세요. 언어: {names}.
- 자연스러운 구어체. 직역 금지, 그 나라 시청자가 바로 이해하게(한국 고유 개념은 짧게 풀어 설명).
- 원문에 없는 사실·숫자는 추가하지 말 것. 첫 문장은 훅이 되게.
- 각 언어 대본은 약 {words}단어(소리 내 읽으면 약 {target:.0f}초). 너무 길면 덜 중요한 문장을 줄이세요.
- title: 각 언어 영상 제목 (60자 이내, 호기심 유발), desc: 2문장 설명 + 마지막 줄에 해시태그 3개.

[제목] {title}
[대본]
{str(f.get('narration', ''))[:1800]}

JSON만 출력: {{"de": {{"text": "...", "title": "...", "desc": "..."}}, ...}}"""
    res = gs.ask_models(client, models, "당신은 숙련된 영상 번역가입니다. JSON만 출력합니다.", prompt, 3500, 2,
                        lambda t: curate._json_from(t) if isinstance(curate._json_from(t), dict) else None)
    return res or {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=10); ap.add_argument("--indexes", default=""); ap.add_argument("--langs", default="de,no,nl")
    ap.add_argument("--min-views", type=int, default=0); ap.add_argument("--rap", action="store_true", help="랩 버전도 포함")
    a = ap.parse_args(); langs = [x for x in a.langs.split(",") if x in LANGS]
    import generate_script as gs, curate
    from groq import Groq
    db = gs.load_db(); curate.sync_stats(db)
    if a.indexes.strip(): ids = [int(x) for x in re.findall(r"\d+", a.indexes)]
    else:
        pool = [i for i, f in enumerate(db) if f.get("youtube_id") and f.get("yt_views") is not None and (a.rap or not f.get("rap")) and f.get("narration") and f["yt_views"] >= a.min_views and not f.get("dubbed")]
        ids = sorted(pool, key=lambda i: -db[i]["yt_views"])[:a.top]
    if not ids: sys.exit("대상 소재가 없습니다 (업로드 + 조회수 통계 필요)")
    key = os.getenv("GROQ_API_KEY")
    if not key: sys.exit("GROQ_API_KEY 가 없습니다")
    client = Groq(api_key=key, timeout=90.0); models = gs.pick_models(client, None)
    OUT.mkdir(exist_ok=True); tmp = OUT / "_tmp"; tmp.mkdir(exist_ok=True); md = ["# 더빙 파일 목록", "", "Studio > 콘텐츠 > 영상 > 자막 > 언어 추가 > 해당 언어 '오디오' 업로드, '제목 및 설명'에 아래를 붙여넣기. (조회수 순)", ""]; meta = []
    for i in ids:
        f = db[i]; target = float(f.get("yt_sec") or max(20, len(str(f.get("narration", ""))) / 8.5))
        print(f"[{i}] {f.get('title_line1', '')} ({f.get('yt_views')}회, 목표 {target:.0f}초)")
        tr = translate(client, models, f, langs, target)
        md += [f"## {i} · {f.get('title_line1', '')} {f.get('title_line2', '')} · https://youtu.be/{f['youtube_id']} ({f.get('yt_views')}회, {target:.0f}초)", ""]
        for l in langs:
            t = (tr.get(l) or {}).get("text", "").strip()
            if not t: md.append(f"- {LANGS[l][0]}: 번역 실패 (다시 실행하면 이어서)"); continue
            raw = tmp / f"{i}_{l}.mp3"; fin = OUT / f"{i}_{l}.mp3"
            try:
                eng = synth(t, l, raw); d, r = fit(raw, fin, target)
            except Exception as e:
                md.append(f"- {LANGS[l][0]}: 음성 실패 ({type(e).__name__})"); print("   실패:", e); continue
            warn = "" if abs(d - target) < 1.5 else f" ⚠ 길이 {d:.0f}초(원본 {target:.0f}초와 차이)"
            print(f"   {l}: {d:.1f}초 · {r:.2f}배속 · {eng}{warn}")
            md += [f"### {LANGS[l][0]} — `{fin.name}` ({d:.0f}초, {r:.2f}배속{warn})", f"- 제목: {tr[l].get('title', '')}", f"- 설명: {str(tr[l].get('desc', '')).replace(chr(10), ' / ')}", ""]
            meta.append({"idx": i, "lang": l, "file": fin.name, "dur": round(d, 1), "title": tr[l].get("title", ""), "desc": tr[l].get("desc", ""), "speed": round(r, 2)})
    (OUT / "README.md").write_text("\n".join(md), encoding="utf-8"); (OUT / "dub.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    for i in ids:
        if any(m["idx"] == i for m in meta): db[i]["dubbed"] = sorted({m["lang"] for m in meta if m["idx"] == i})
    gs.save_db(db); print(f"완료: 파일 {len(meta)}개 → {OUT}/")


if __name__ == "__main__":
    main()
