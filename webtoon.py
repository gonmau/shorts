"""웹툰 컷 쇼츠 (일상 코미디): 소재 한 줄 -> 컷 시나리오(Groq) -> 컷 이미지(Cloudflare, 캐릭터 시트 고정) -> 말풍선 합성 세로 영상.
  python webtoon.py script "배달 시킬까 말까" --cuts 6      # webtoon/<ep>/episode.json
  python webtoon.py images <ep> [--cands 2]                  # cut_NN_k.png 후보
  python webtoon.py pick <ep> 1=2 3=1                        # 컷별 쓸 후보 지정(기본 1)
  python webtoon.py video <ep>                               # <ep>/episode.mp4 (1080x1920)
필요: GROQ_API_KEY, CF_ACCOUNT_ID, CF_API_TOKEN. 캐릭터/그림체: characters.json"""
import argparse, base64, io, json, os, re, subprocess, sys, time
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "webtoon"
CF_MODEL = "@cf/black-forest-labs/flux-1-schnell"
W, H, PANEL = 1080, 1920, 1080


def chars():
    return json.loads((ROOT / "characters.json").read_text(encoding="utf-8"))


def ep_dir(ep):
    return OUT / ep


def load(ep):
    return json.loads((ep_dir(ep) / "episode.json").read_text(encoding="utf-8"))


def save(ep, d):
    ep_dir(ep).mkdir(parents=True, exist_ok=True)
    (ep_dir(ep) / "episode.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


SCRIPT_PROMPT = """한국어 일상 코미디 웹툰 쇼츠 대본을 {n}컷으로 쓰세요.
시리즈: {series}
등장인물: {cast}
소재: {topic}

규칙:
- 컷마다 장면 묘사(scene)는 **영어 한 문장**, 구도·행동·배경만(글자·말풍선·유명인 금지). 주인공 외형 묘사는 쓰지 말 것(자동으로 붙음).
- who: 그 컷에 그려질 인물 키 목록(예 ["gon","tofu"]). 얼굴 클로즈업은 줄이고 뒷모습·손·소품·중경을 섞으세요.
- lines: 대사 배열 [{{"who":"gon|tofu|narr","text":"..."}}]. 컷당 1~2개, 대사 한 개는 18자 이내, 구어체. narr는 상황 설명 자막.
- 흐름: 1컷 상황 제시 → 중간 전개 → 마지막 컷 두부의 한 줄 팩트 폭격으로 반전. 두부는 시니컬하고 곤이만 말이 들림.
- 공감되는 자취생 일상, 비속어 금지. 장면 묘사는 건전하게: 침대·욕실·잠옷·누운 자세·술·신체 묘사를 피하고 부엌·거실·책상·소파·현관·편의점 같은 장소와 옷을 다 입은 모습으로(이미지 AI의 NSFW 필터 오탐 방지).
- title: 25자 이내 쇼츠 제목, hook: 첫 컷 위에 크게 보일 5~12자 훅 문구.
출력은 JSON 객체 하나만: {{"title":"","hook":"","cuts":[{{"scene":"","who":[],"lines":[{{"who":"","text":""}}]}}]}}"""


def _json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m: return None
    try: return json.loads(m.group(0))
    except Exception: return None


def check_ep(d, n):
    """시나리오 형식 검증: 문제 문자열 또는 None"""
    cuts = (d or {}).get("cuts")
    if not isinstance(cuts, list) or len(cuts) != n: return f"cuts 가 정확히 {n}개여야 함(현재 {len(cuts) if isinstance(cuts, list) else '없음'})"
    keys = set(chars()["characters"])
    for i, c in enumerate(cuts, 1):
        if not str(c.get("scene", "")).strip(): return f"{i}컷 scene 없음"
        c["who"] = [w for w in (c.get("who") or []) if w in keys]
        ls = [l for l in (c.get("lines") or []) if isinstance(l, dict) and str(l.get("text", "")).strip()]
        if not ls: return f"{i}컷 대사 없음"
        for l in ls:
            if l.get("who") not in keys and l.get("who") != "narr": l["who"] = "narr"
            l["text"] = str(l["text"]).strip()
            if len(l["text"]) > 26: return f"{i}컷 대사가 너무 김: {l['text']}"
        c["lines"] = ls[:2]
    d["title"] = str(d.get("title") or "").strip()[:40] or "곤이의 하루"
    d["hook"] = str(d.get("hook") or "").strip()[:16]
    return None


def cmd_script(a):
    import generate_script as G
    from groq import Groq
    ch = chars(); n = a.cuts
    cast = "; ".join(f"{k}={v['name']}({v['desc'].split(',')[0]})" for k, v in ch["characters"].items())
    client = Groq(api_key=os.environ["GROQ_API_KEY"].strip(), timeout=90.0)
    models = G.pick_models(client)
    fb = ""; d = None
    for _ in range(3):
        p = SCRIPT_PROMPT.format(n=n, series=ch["series"], cast=cast, topic=a.topic) + (f"\n\n[이전 시도의 문제] {fb}" if fb else "")
        got = G.ask_models(client, models, "당신은 한국 숏폼 웹툰 작가입니다. JSON만 출력합니다.", p, 2500, 2, _json)
        fb = check_ep(got, n)
        if got and not fb: d = got; break
    if not d: sys.exit(f"시나리오 생성 실패: {fb}")
    ep = a.name or time.strftime("%m%d_%H%M")
    d["topic"] = a.topic; d["picks"] = {}
    save(ep, d)
    print(f"에피소드 {ep}: {d['title']} / 훅 {d['hook']}")
    for i, c in enumerate(d["cuts"], 1): print(f" {i}컷 {c['scene']} | " + " / ".join(f"{l['who']}:{l['text']}" for l in c["lines"]))


_RISKY = {r"\bbed(room)?s?\b": "room", r"\b(shower|bath(room|tub)?|toilet)\b": "kitchen", r"\b(naked|nude|underwear|lingerie|pajamas?|nightgown|shirtless)\b": "hoodie",
          r"\b(lying|laying|sleeping|asleep)\b": "sitting", r"\b(kiss(ing)?|hug(ging)?|sexy|seductive|body|bodies|chest|legs?)\b": "", r"\b(blood|gun|knife|drunk|alcohol|beer|soju)\b": "snack",
          r"\bchubby\b": "plump", r"\byoung (korean )?(man|woman|boy|girl)\b": "cartoon character"}


def soften(text):
    """Cloudflare NSFW 필터가 오탐하기 쉬운 단어(침대·욕실·누운 자세 등)를 무난한 말로 바꾼다"""
    for pat, rep in _RISKY.items():
        text = re.sub(pat, rep, text, flags=re.I)
    return re.sub(r"\s{2,}", " ", text).strip()


def prompt_variants(c):
    """(1) 원래 프롬프트 (2) 위험 단어를 순화 (3) 장면을 단순한 거실 장면으로 대체. NSFW(8007)로 거절될 때 차례로 시도"""
    ch = chars(); who = c.get("who") or []; cast = ". ".join(soften(ch["characters"][k]["desc"]) for k in who)
    st = ch["style"] + ", wholesome family-friendly cartoon, fully clothed"
    first = cut_prompt(c)
    second = f"{soften(c['scene'])}. Characters: {cast}. Style: {st}" if cast else f"{soften(c['scene'])}. Style: {st}"
    third = f"{cast}, standing in a cozy living room, simple background. Style: {st}" if cast else f"a cozy living room. Style: {st}"
    fourth = f"{soften(c['scene'])}. Style: {st}"                                   # 인물 묘사 없이 장면만
    fifth = f"an empty cozy living room with a sofa and a small table, simple background. Style: {st}"   # 최후: 인물 없는 배경 컷
    return [first, second, third, fourth, fifth]


def cut_prompt(c):
    ch = chars(); who = c.get("who") or []
    cast = ". ".join(ch["characters"][k]["desc"] for k in who)
    return f"{c['scene']}. Characters: {cast}. Style: {ch['style']}" if cast else f"{c['scene']}. Style: {ch['style']}"


_NOSEED = False


def _cf(prompt, seed, sess):
    """seed 를 받는 모델이면 같이 보내고, 400(스키마 거부)이면 seed 없이 다시 시도해 이후엔 seed 를 안 보낸다. 프롬프트는 2000자 이내."""
    global _NOSEED
    acc, tok = os.environ["CF_ACCOUNT_ID"].strip(), os.environ["CF_API_TOKEN"].strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{CF_MODEL}"
    body = {"prompt": prompt[:2000], "steps": 4}
    if not _NOSEED: body["seed"] = int(seed)
    r = sess.post(url, headers={"Authorization": f"Bearer {tok}"}, json=body, timeout=120)
    if r.status_code == 400 and "seed" in body:
        print(f"  (seed 거부됨: {r.text[:160]}) -> seed 없이 재시도")
        _NOSEED = True; body.pop("seed")
        r = sess.post(url, headers={"Authorization": f"Bearer {tok}"}, json=body, timeout=120)
    if r.status_code == 429: raise RuntimeError("Cloudflare 한도 초과(429): " + r.text[:300])
    if r.status_code >= 400: raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
    b64 = (r.json().get("result") or {}).get("image")
    if not b64: raise RuntimeError("응답에 이미지 없음")
    return base64.b64decode(b64)


def gen_image(prompt, seed, dest, gen=None):
    raw = (gen or (lambda p, s: _cf(p, s, requests.Session())))(prompt, seed)
    im = Image.open(io.BytesIO(raw)).convert("RGB"); w, h = im.size; s = min(w, h)
    im = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s)).resize((PANEL, PANEL))
    Path(dest).parent.mkdir(parents=True, exist_ok=True); im.save(dest, "PNG")


def _need(ep):
    """이미지가 없는 컷은 가장 가까운 컷 이미지를 복사해 채워 영상은 끝까지 만들 수 있게 한다(경고 표시, 나중에 그 컷만 다시 생성 가능). 한 장도 없으면 실패 종료."""
    import shutil
    d = load(ep); n = len(d["cuts"]); fol = ep_dir(ep)
    have = {i: sorted(fol.glob(f"cut_{i:02d}_*.png")) for i in range(1, n + 1)}
    ok = [i for i in have if have[i]]
    if not ok: sys.exit("이미지가 한 장도 없습니다 - 위 ⚠ 로그의 원인(한도 429·키 오류 등)을 확인하세요")
    miss = [i for i in have if not have[i]]
    for i in miss:
        near = min(ok, key=lambda h: (abs(h - i), h > i)); shutil.copy2(have[near][0], fol / f"cut_{i:02d}_1.png")
    if miss: print(f"  ⚠ 이미지를 못 만든 컷 {miss} 은(는) 가까운 컷 그림으로 임시 대체했습니다. 그 컷만 다시 만들려면: 해당 cut_NN_1.png 를 지우고 images 를 다시 실행")


def cmd_images(a, gen=None):
    d = load(a.ep); ch = chars(); sess = requests.Session()
    gf = gen or (lambda p, s: _cf(p, s, sess)); made = fail = 0
    for i, c in enumerate(d["cuts"], 1):
        base = ch["characters"][c["who"][0]]["seed"] if c.get("who") else 7
        for k in range(1, a.cands + 1):
            dest = ep_dir(a.ep) / f"cut_{i:02d}_{k}.png"
            if dest.exists() and not a.force: continue
            try:
                last = None
                for vi, pr in enumerate(prompt_variants(c)):
                    try:
                        gen_image(pr, base + i * 10 + k, dest, gf); made += 1; last = None
                        if vi: print(f"  ({i}컷 후보{k}: NSFW 오탐 → 순화한 프롬프트{vi}로 생성)")
                        break
                    except Exception as e1:
                        last = e1
                        if "8007" not in str(e1) and "NSFW" not in str(e1): raise
                if last: raise last
            except Exception as e:
                fail += 1; print(f"  ⚠ {i}컷 후보{k} 실패: {e}")
                if "429" in str(e): print("한도 초과: 여기서 멈춤. 내일 다시 이어서(이미 만든 건 건너뜀)"); _need(a.ep); return made, fail
    print(f"이미지 완료: 새로 {made}장, 실패 {fail}장")
    _need(a.ep)
    return made, fail


def cmd_pick(a):
    d = load(a.ep)
    for kv in a.pairs:
        c, k = kv.split("="); d.setdefault("picks", {})[str(int(c))] = int(k)
    save(a.ep, d); print("선택:", d["picks"])


def _font(size, fid="jua"):
    import fonts
    p = fonts.path(fid)
    return ImageFont.truetype(p, size) if p else ImageFont.load_default()


def _wrap(draw, text, font, maxw):
    lines, cur = [], ""
    for ch_ in text:
        if draw.textlength(cur + ch_, font=font) > maxw and cur: lines.append(cur); cur = ch_
        else: cur += ch_
    return lines + ([cur] if cur else [])


def bubble(im, text, who, slot, narr_top=False):
    """패널 위에 말풍선(곤이=왼쪽 아래, 두부=오른쪽 위쪽) 또는 상단 자막 상자(narr)"""
    dr = ImageDraw.Draw(im); f = _font(54); pad = 26; maxw = 640
    ls = _wrap(dr, text, f, maxw); lh = 66
    tw = max(dr.textlength(l, font=f) for l in ls); bw, bh = int(tw + pad * 2), lh * len(ls) + pad * 2 - 8
    if who == "narr": x, y = (PANEL - bw) // 2, 40 + slot * (bh + 14); fill = (255, 255, 255)
    elif who == "tofu": x, y = PANEL - bw - 50, 70 + slot * (bh + 40); fill = (255, 255, 255)
    else: x, y = 50, PANEL - bh - 90 - slot * (bh + 40); fill = (255, 245, 150)
    dr.rounded_rectangle((x, y, x + bw, y + bh), 28, fill=fill, outline=(0, 0, 0), width=5)
    if who != "narr":
        tx = x + (bw - 70 if who == "tofu" else 60); ty = y + bh if who == "gon" else y + bh
        dr.polygon([(tx - 22, y + bh - 3), (tx + 22, y + bh - 3), (tx + (8 if who == "tofu" else -8), y + bh + 44)], fill=fill, outline=(0, 0, 0))
        dr.line([(tx - 20, y + bh - 2), (tx + 20, y + bh - 2)], fill=fill, width=6)
    for j, l in enumerate(ls): dr.text((x + pad, y + pad - 6 + j * lh), l, font=f, fill=(0, 0, 0))


def frame(d, i, panel_path, dest):
    c = d["cuts"][i - 1]; im = Image.new("RGB", (W, H), (255, 255, 255)); dr = ImageDraw.Draw(im)
    pan = Image.open(panel_path).convert("RGB").resize((PANEL, PANEL)); top = (H - PANEL) // 2 + 40
    for sl, l in enumerate(c["lines"]): bubble(pan, l["text"], l["who"], sl)
    im.paste(pan, (0, top)); dr.rectangle((0, top, W, top + PANEL), outline=(0, 0, 0), width=6)
    ft = _font(68, "blackhan"); title = d.get("hook") if i == 1 and d.get("hook") else d.get("title", "")
    for j, l in enumerate(_wrap(dr, title, ft, W - 120)[:2]): dr.text((60, 150 + j * 84), l, font=ft, fill=(0, 0, 0))
    dr.text((60, top + PANEL + 40), f"{i}/{len(d['cuts'])}", font=_font(44), fill=(120, 120, 120))
    im.save(dest, "PNG")


def cmd_video(a):
    d = load(a.ep); folder = ep_dir(a.ep); segs = []
    for i, c in enumerate(d["cuts"], 1):
        k = (d.get("picks") or {}).get(str(i), 1); pp = folder / f"cut_{i:02d}_{k}.png"
        if not pp.exists():
            alt = sorted(folder.glob(f"cut_{i:02d}_*.png"))
            if not alt: sys.exit(f"{i}컷 이미지가 없습니다: images 먼저 실행")
            pp = alt[0]
        fp = folder / f"frame_{i:02d}.png"; frame(d, i, pp, fp)
        dur = max(2.6, 1.4 + 0.13 * sum(len(l["text"]) for l in c["lines"])); sp = folder / f"seg_{i:02d}.mp4"
        fr = int(dur * 30)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(fp), "-vf",
                        f"zoompan=z='min(zoom+0.0006,1.06)':d={fr}:s={W}x{H}:fps=30,format=yuv420p", "-t", f"{dur:.2f}", "-c:v", "libx264", "-r", "30", str(sp)], check=True)
        segs.append(sp)
    lst = folder / "list.txt"; lst.write_text("".join(f"file '{s.name}'\n" for s in segs), encoding="utf-8")
    cat = folder / "_cat.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(cat)], check=True)
    out = folder / "episode.mp4"; bgm = sorted((ROOT / "bgm").glob("*.mp3")) + sorted((ROOT / "bgm").glob("*.wav"))
    if bgm:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(cat), "-stream_loop", "-1", "-i", str(bgm[0]), "-filter:a", "volume=0.25", "-map", "0:v", "-map", "1:a", "-shortest",
                        "-c:v", "copy", "-c:a", "aac", str(out)], check=True)
    else:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(cat), "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest", "-c:v", "copy", "-c:a", "aac", str(out)], check=True)
    print("영상:", out)


def main():
    p = argparse.ArgumentParser(); sp = p.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("script"); s.add_argument("topic"); s.add_argument("--cuts", type=int, default=6); s.add_argument("--name", default="")
    i = sp.add_parser("images"); i.add_argument("ep"); i.add_argument("--cands", type=int, default=2); i.add_argument("--force", action="store_true")
    k = sp.add_parser("pick"); k.add_argument("ep"); k.add_argument("pairs", nargs="+")
    v = sp.add_parser("video"); v.add_argument("ep")
    a = p.parse_args(); {"script": cmd_script, "images": cmd_images, "pick": cmd_pick, "video": cmd_video}[a.cmd](a)


if __name__ == "__main__":
    main()
