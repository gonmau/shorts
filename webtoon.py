"""웹툰 컷 쇼츠 (일상 코미디): 소재 한 줄 -> 컷 시나리오(Groq) -> 컷 이미지(Cloudflare, 캐릭터 시트 고정) -> 말풍선 합성 세로 영상.
  python webtoon.py script "배달 시킬까 말까" [--cuts auto|N]      # webtoon/<ep>/episode.json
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


def _json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m: return None
    try: return json.loads(m.group(0))
    except Exception: return None


def _fit_line(l, force=False):
    """긴 대사를 자동으로 다듬는다: 곤이의 긴 입 밖 대사는 속마음(think)으로 바꾸고, 그래도 길면 첫 문장만 남기고, force 면 글자 수에서 자른다."""
    t = l["text"]; lim = 44 if l["who"] == "think" else 26
    if len(t) > lim and l["who"] == "gon" and len(t) <= 44: l["who"] = "think"; return t          # 길게 고민하는 말 = 속마음
    if len(t) > lim:
        first = re.split(r"(?<=[.!?…])\s+", t)[0].strip()
        if 4 <= len(first) <= lim and l["who"] != "gon": return first
        if l["who"] == "gon" and 4 <= len(first) <= 44: l["who"] = "think"; return first
    if len(t) > lim and force:
        if l["who"] == "gon": l["who"] = "think"; lim = 44
        cut = t[:lim - 1]; sp = cut.rfind(" ")
        return (cut[:sp] if sp >= lim // 2 else cut).rstrip(",. ") + "…"
    return t


def check_ep(d, n, force=False):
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
            if l.get("who") not in keys and l.get("who") not in ("narr", "think"): l["who"] = "narr"
            l["text"] = str(l["text"]).strip()
            l["text"] = _fit_line(l, force)
            if len(l["text"]) > (44 if l["who"] == "think" else 26): return f"{i}컷 대사가 너무 김: {l['text']}"
        c["lines"] = ls[:3]
    d["title"] = str(d.get("title") or "").strip()[:40] or "곤이의 하루"
    d["hook"] = str(d.get("hook") or "").strip()[:16]
    return None


def _llm():
    import generate_script as G
    from groq import Groq
    client = Groq(api_key=os.environ["GROQ_API_KEY"].strip(), timeout=90.0)
    models = G.pick_models(client)
    best = ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "llama-3.1-70b-versatile", "openai/gpt-oss-20b", "gemma2-9b-it", "llama-3.1-8b-instant"]   # 웃긴 글은 큰 모델 먼저 (기본 순서는 8B 가 첫째라 밋밋해짐)
    return client, sorted(models, key=lambda m: best.index(m) if m in best else 99), G.ask_models


def _show(d):
    for i, c in enumerate(d["cuts"], 1): print(f" {i}컷 {c['scene']} | " + " / ".join(f"{l['who']}:{l['text']}" for l in c["lines"]))


PROFILE_SHOTS = {
    "gon": "front-facing chest-up portrait of {cast}, big friendly smile, simple pale background, centered, bold clean outlines",
    "tofu": "front-facing portrait of {cast}, centered, smug expression, simple pale background, bold clean outlines",
    "both": "{cast}, sitting side by side facing the viewer, centered, simple pale background, bold clean outlines",
}


def cmd_profile(a, gen=None):
    """인스타·유튜브 프로필용 정사각형 이미지 (곤이 / 두부 / 둘이 함께). webtoon/profile/<who>_<k>.png (1080x1080, 원형 크롭에서 안 잘리게 가운데 배치)"""
    ch = chars(); sess = requests.Session(); gf = gen or (lambda p, s: _cf(p, s, sess)); made = fail = 0
    for who in (["gon", "tofu", "both"] if a.who == "all" else [a.who]):
        keys = ["gon", "tofu"] if who == "both" else [who]; cast = " and ".join(ch["characters"][k]["desc"] for k in keys)
        for k in range(1, a.cands + 1):
            dest = OUT / "profile" / f"{who}_{k}.png"
            if dest.exists() and not a.force: continue
            base = f"{PROFILE_SHOTS[who].format(cast=cast)}. Style: {ch['style']}"
            for vi, pr in enumerate([base, soften(base), f"{soften(PROFILE_SHOTS[who].format(cast=cast))}. Style: black and white ink cartoon, wholesome"]):
                try:
                    gen_image(pr, 0, dest, gf); made += 1; break
                except Exception as e:
                    if "429" in str(e): print("한도 초과: 여기서 멈춤", e); return made, fail
                    if "8007" not in str(e) and "NSFW" not in str(e): print(f"  ⚠ {who} 후보{k} 실패: {e}"); fail += 1; break
            else:
                fail += 1; print(f"  ⚠ {who} 후보{k}: NSFW 오탐으로 실패")
    print(f"프로필 이미지: 새로 {made}장, 실패 {fail}장 -> {OUT / 'profile'}"); return made, fail


CAPTION_PROMPT = """아래 웹툰 쇼츠(곤이와 두부, 일상 코미디) 에피소드의 업로드용 글을 쓰세요.
제목: {title}
대사 흐름:
{lines}

만들 것:
- insta: 인스타 릴스 캡션. 첫 줄은 스크롤을 멈추게 하는 한 줄(공감 질문이나 상황), 이어서 1~2줄 짧게, 마지막 줄은 댓글을 유도하는 질문(예: "여러분은 몇 시까지 참아봤나요?"). 이모지 2~4개. 광고성 문구·구독 구걸 금지. 줄바꿈은 \\n.
- hashtags: 인스타 해시태그 8~12개(#웹툰 #일상툰 #자취생 처럼 한국어 위주, 소재 관련 2~3개, '#' 포함, 공백으로 구분한 한 문자열)
- yt_title: 유튜브 쇼츠 제목 40자 이내(끝에 #Shorts 는 붙이지 말 것)
- yt_desc: 유튜브 설명 2~3줄(+ 마지막 줄에 해시태그 3개)
JSON 하나만: {{"insta":"","hashtags":"","yt_title":"","yt_desc":""}}"""


def cmd_caption(a, llm=None):
    """업로드용 글 자동 생성: <ep>/caption.txt (인스타 캡션+해시태그, 유튜브 제목·설명). 실패해도 기본 문안으로 대체."""
    d = load(a.ep); lines = "\n".join(f"{i}컷 " + " / ".join(f"{l['who']}:{l['text']}" for l in c["lines"]) for i, c in enumerate(d["cuts"], 1))
    cap = None
    try:
        client, models, ask = llm or _llm()
        cap = ask(client, models, "당신은 한국 숏폼 웹툰 계정 운영자입니다. JSON만 출력합니다.", CAPTION_PROMPT.format(title=d["title"], lines=lines), 900, 2, _json)
    except Exception as e:
        print(f"  (캡션 생성 실패, 기본 문안 사용: {e})")
    cap = cap if isinstance(cap, dict) and cap.get("insta") else {}
    insta = str(cap.get("insta") or f"{d['title']} 🐈\n여러분은 어떠세요?").replace("\\n", "\n")
    tags = str(cap.get("hashtags") or "#웹툰 #일상툰 #자취생 #고양이 #공감 #곤이와두부")
    yt_t = str(cap.get("yt_title") or d["title"])[:60]; yt_d = str(cap.get("yt_desc") or d["title"]).replace("\\n", "\n")
    txt = f"[인스타 릴스 캡션]\n{insta}\n\n{tags}\n\n[유튜브 제목]\n{yt_t}\n\n[유튜브 설명]\n{yt_d}\n"
    ep_dir(a.ep).mkdir(parents=True, exist_ok=True); (ep_dir(a.ep) / "caption.txt").write_text(txt, encoding="utf-8")
    d["caption"] = {"insta": insta, "hashtags": tags, "yt_title": yt_t, "yt_desc": yt_d}; save(a.ep, d); print(txt)


def cmd_notify(a, post=None):
    """디스코드로: 상태+실행/아티팩트 링크, 영상 파일(작으면 첨부), 인스타 캡션·유튜브 제목·설명(각각 별도 메시지 = 길게 눌러 복사)."""
    import notify_discord as N
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not url and not post: print("DISCORD_WEBHOOK_URL 없음: 디스코드 알림 건너뜀"); return
    send = post or (lambda t: N.post_long(url, t))
    d = load(a.ep); folder = ep_dir(a.ep); links = [x for x in (os.environ.get("RUN_URL", ""), os.environ.get("ART_URL", "")) if x]
    send(f"🐈 웹툰 쇼츠 완성: {d['title']} ({d.get('ep_no', '?')}화)\n" + ("▶ 영상·그림 다운로드(아티팩트): " + links[-1] + "\n" if len(links) > 1 else "") + ("▶ 실행 로그: " + links[0] if links else ""))
    mp4 = folder / "episode.mp4"
    if mp4.exists() and mp4.stat().st_size <= 9 * 1024 * 1024 and not post and url:
        N.post_file(url, mp4, "🎬 episode.mp4 (길게 눌러 저장 → 인스타 릴스·유튜브 쇼츠에 업로드)")
    elif mp4.exists() and not post: print(f"영상 {mp4.stat().st_size/1e6:.1f}MB: 디스코드 첨부 제한으로 아티팩트 링크만 보냄")
    c = d.get("caption") or {}
    if c:
        send("📝 인스타 릴스 캡션 (길게 눌러 복사)")
        send(c["insta"]); send(c["hashtags"])
        send("▶ 유튜브 제목\n" + c["yt_title"]); send("▶ 유튜브 설명\n" + c["yt_desc"])


def cmd_script(a, llm=None):
    import webtoon_script as WS
    client, models, ask = llm or _llm(); ep = a.name or time.strftime("%m%d_%H%M")
    d, rv = WS.make_episode(a.topic, a.cuts, a.ep_no, client, models, ask, check_ep, notes=getattr(a, "notes", "") or "")
    d["topic"] = a.topic; d["picks"] = {}; save(ep, d)
    print(f"에피소드 {ep} ({a.ep_no}화): {d['title']} / 훅 {d['hook']} / 최종 점검 {rv[-1].get('score')}/10"); _show(d)
    if rv[-1].get("issues"): print("남은 지적:", " | ".join(rv[-1]["issues"]))


def cmd_revise(a, llm=None):
    import webtoon_script as WS
    client, models, ask = llm or _llm(); d = load(a.ep)
    nd = WS.revise_with_note(d, a.note, len(d["cuts"]), client, models, ask, check_ep)
    for k in ("title", "hook", "cuts"): d[k] = nd[k]
    d["picks"] = {}; save(a.ep, d); print(f"수정 반영: {d['title']}"); _show(d)
    print("※ 장면이 바뀌었으니 images 를 --force 로 다시 만들어야 그림이 대본과 맞습니다 (대사만 바뀐 컷은 그림 재생성 불필요)")


def cmd_log(a):
    """에피소드를 series_log.json 에 기록(다음 화 기획 때 반복 방지·연속성). 요약은 대사에서 자동 생성."""
    d = load(a.ep); lp = Path(__file__).resolve().parent / "series_log.json"
    try: arr = json.loads(lp.read_text(encoding="utf-8"))
    except Exception: arr = []
    summ = a.summary or " → ".join((c["lines"][-1]["text"]) for c in d["cuts"][:: max(1, len(d["cuts"]) // 3)])[:140]
    arr = [x for x in arr if x.get("ep") != d.get("ep_no")] + [{"ep": d.get("ep_no", len(arr) + 1), "title": d["title"], "summary": summ}]
    lp.write_text(json.dumps(arr, ensure_ascii=False, indent=1), encoding="utf-8"); print(f"series_log.json 기록: {d.get('ep_no')}화 {d['title']}")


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
    second = f"{soften(clean_scene(c))}. Characters: {cast}. Style: {st}" if cast else f"{soften(clean_scene(c))}. Style: {st}"
    third = f"{cast}, standing in a cozy living room, simple background. Style: {st}" if cast else f"a cozy living room. Style: {st}"
    fourth = f"{soften(clean_scene(c))}. Style: {st}"                                   # 인물 묘사 없이 장면만
    fifth = f"an empty cozy living room with a sofa and a small table, simple background. Style: {st}"   # 최후: 인물 없는 배경 컷
    return [first, second, third, fourth, fifth]


def clean_scene(c):
    """장면 문장을 캐릭터 일관성에 맞게 정리: 'a man/the cat' 같은 일반 명사를 캐릭터 이름으로, 머리가 안 보이는 뒷모습·후드 쓴 모습은 측면으로"""
    sc = str(c["scene"]); who = c.get("who") or []
    if "gon" in who: sc = re.sub(r"\b(?:a|the)\s+(?:young\s+|tired\s+|lonely\s+)?(?:man|guy|person|boy|male|figure|adult|character|protagonist)\b", "Gon", sc, flags=re.I)
    if "tofu" in who: sc = re.sub(r"\b(?:a|the)\s+(?:plump\s+|white\s+|fat\s+|small\s+)?(?:cat|kitten|pet|animal)\b", "Tofu", sc, flags=re.I)
    sc = re.sub(r"\b(?:from behind|back view|rear view|seen from the back|facing away(?: from the viewer)?|with (?:his|the) back to the camera|hood up)\b", "in side view", sc, flags=re.I)
    sc = re.sub(r"(?:,\s*)?in side view(?:,?\s*in side view)+", ", in side view", sc)
    return re.sub(r"\s{2,}", " ", sc).strip().rstrip(".")


def cut_prompt(c):
    ch = chars(); who = c.get("who") or []
    cast = ". ".join(ch["characters"][k]["desc"] for k in who)
    sc = clean_scene(c)
    return f"{sc}. Characters: {cast}. Style: {ch['style']}" if cast else f"{sc}. Style: {ch['style']}"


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
    m = int(s * 0.055)                                                       # 모델이 모서리에 넣는 서명·로고를 없애려고 가장자리 5.5%를 잘라낸다
    im = im.crop(((w - s) // 2 + m, (h - s) // 2 + m, (w - s) // 2 + s - m, (h - s) // 2 + s - m)).resize((PANEL, PANEL))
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


VISION_PROMPT = """웹툰 컷 이미지를 엄격하게 점검하세요.
이 컷의 장면 설명: {scene}
그려져야 하는 인물: {who}
(곤이 = 노란 후드를 입은 검은 머리 남자 / 두부 = 옷을 입지 않은 통통한 흰 고양이, 한쪽 귀 접힘)

검사 항목 - 하나라도 해당하면 ok=false:
1. 머리 없음: 후드나 옷만 있고 머리가 안 보이거나, 완전한 뒷모습이라 얼굴 방향을 알 수 없음
2. 다른 인물: 곤이·두부 외의 사람(아이, 여자, 다른 남자 등)이나 다른 동물이 있음
3. 인물 불일치: 있어야 할 인물이 없음, 곤이가 노란 후드가 아님, 두부가 옷·후드를 입음
4. 글자·서명·로고·워터마크가 이미지에 보임(말풍선 없이 그려져야 함)
5. 심하게 깨진 손·얼굴·몸(팔다리 개수 이상 등)
6. 장면이 어색함(말이 안 되는 자세·구도)
JSON 하나만: {{"ok":true,"issues":["해당 항목을 한 줄씩"]}}"""

_VM = {}


def vision_model(client):
    """Groq 에서 이미지를 볼 수 있는 모델을 찾는다(llama-4 scout/maverick 등). 없으면 None."""
    if "m" in _VM: return _VM["m"]
    try:
        ids = [m.id for m in client.models.list().data]
    except Exception:
        ids = []
    pref = [m for m in ids if "llama-4" in m and ("scout" in m or "maverick" in m)] + [m for m in ids if "vision" in m]
    _VM["m"] = pref[0] if pref else None
    return _VM["m"]


def vision_check(client, path, c):
    """컷 그림 점검: (True, []) / (False, [문제들]) / (None, 사유=점검 불가). 실패해도 파이프라인은 계속 간다."""
    vm = vision_model(client)
    if not vm: return None, "비전 모델 없음"
    try:
        im = Image.open(path).convert("RGB").resize((640, 640)); b = io.BytesIO(); im.save(b, "JPEG", quality=85)
        url = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
        who = ", ".join(chars()["characters"][k]["name"] for k in (c.get("who") or [])) or "인물 없음(배경)"
        r = client.chat.completions.create(model=vm, temperature=0, max_tokens=350, messages=[{"role": "user", "content": [
            {"type": "text", "text": VISION_PROMPT.format(scene=c.get("scene", ""), who=who)}, {"type": "image_url", "image_url": {"url": url}}]}])
        d = _json(r.choices[0].message.content)
        if not isinstance(d, dict) or "ok" not in d: return None, "응답 해석 실패"
        return bool(d["ok"]), [str(x) for x in (d.get("issues") or [])][:4]
    except Exception as e:
        return None, str(e)[:100]


def _fix_prompt(pr, issues):
    """점검에서 나온 문제를 프롬프트에 반영해 다시 그리게 한다."""
    t = " ".join(issues)
    add = []
    if re.search(r"머리|뒷모습|얼굴", t): add.append("character's head, face and messy hair clearly visible, front or three-quarter view")
    if re.search(r"다른 인물|다른 동물|아이|여자", t): add.append("only the listed characters, no other people, no children")
    if re.search(r"옷|후드|노란", t): add.append("the cat wears no clothes; only the man wears a yellow hoodie")
    if re.search(r"글자|서명|로고|워터마크", t): add.append("no text, no signature, no logo")
    return pr + (". " + ". ".join(add) if add else "")


def cmd_images(a, gen=None, vision=None):
    d = load(a.ep); ch = chars(); sess = requests.Session()
    gf = gen or (lambda p, s: _cf(p, s, sess)); made = fail = 0; checks = {}
    vc = vision
    if vc is None and getattr(a, "recheck", 0) and os.environ.get("GROQ_API_KEY"):
        try: _cl = _llm()[0]; vc = lambda pth, cc: vision_check(_cl, pth, cc)
        except Exception as e: print(f"  (그림 점검 준비 실패: {e})")
    vcheck = vc or (lambda pth, cc: (None, "GROQ_API_KEY 없음"))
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
                        for tr in range(getattr(a, "recheck", 0)):               # 그림 점검: 문제 있으면 다시 그리기(한도를 더 쓰므로 횟수 제한)
                            ok, iss = vcheck(dest, c)
                            if ok is None: print(f"  (그림 점검 건너뜀: {iss})"); break
                            if ok: break
                            print(f"  ✗ {i}컷 후보{k} 점검 불통과({tr + 1}차): " + " | ".join(iss))
                            checks.setdefault(str(i), []).append(iss)
                            try: gen_image(_fix_prompt(pr, iss), base + i * 10 + k + 100 * (tr + 1), dest, gf); made += 1
                            except Exception as e2: print(f"    재생성 실패: {e2}"); break
                        break
                    except Exception as e1:
                        last = e1
                        if "8007" not in str(e1) and "NSFW" not in str(e1): raise
                if last: raise last
            except Exception as e:
                fail += 1; print(f"  ⚠ {i}컷 후보{k} 실패: {e}")
                if "429" in str(e): print("한도 초과: 여기서 멈춤. 내일 다시 이어서(이미 만든 건 건너뜀)"); _need(a.ep); return made, fail
    print(f"이미지 완료: 새로 {made}장, 실패 {fail}장")
    if checks: d = load(a.ep); d["image_checks"] = checks; save(a.ep, d)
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
    text = str(text).replace("…", "...").replace("—", "-"); dr = ImageDraw.Draw(im); f = _font(54); pad = 26; maxw = 640      # 폰트에 없는 …·— 는 네모로 나오므로 치환
    ls = _wrap(dr, text, f, maxw); lh = 66
    tw = max(dr.textlength(l, font=f) for l in ls); bw, bh = int(tw + pad * 2), lh * len(ls) + pad * 2 - 8
    if who == "think": x, y = 40, 40 + slot * (bh + 30); fill = (232, 242, 255)
    elif who == "narr": x, y = (PANEL - bw) // 2, 40 + slot * (bh + 14); fill = (255, 255, 255)
    elif who == "tofu": x, y = PANEL - bw - 50, 70 + slot * (bh + 40); fill = (255, 255, 255)
    else: x, y = 50, PANEL - bh - 90 - slot * (bh + 40); fill = (255, 245, 150)
    dr.rounded_rectangle((x, y, x + bw, y + bh), 28, fill=fill, outline=(0, 0, 0), width=5)
    if who == "think":
        for cx, cy, rr in ((x + 50, y + bh + 14, 12), (x + 38, y + bh + 36, 7)): dr.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=fill, outline=(0, 0, 0), width=3)
    elif who != "narr":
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
    s = sp.add_parser("script"); s.add_argument("topic"); s.add_argument("--cuts", type=lambda x: 0 if str(x).strip().lower() in ("auto", "0", "") else int(x), default=0, help="컷 수 (auto/0 = 이야기에 맞게 4~12컷 자동)"); s.add_argument("--name", default=""); s.add_argument("--ep-no", type=int, default=1); s.add_argument("--notes", default="")
    i = sp.add_parser("images"); i.add_argument("ep"); i.add_argument("--cands", type=int, default=2); i.add_argument("--force", action="store_true"); i.add_argument("--recheck", type=int, default=1, help="그림 점검 후 문제 있으면 다시 그리는 최대 횟수(0=끔, 한도를 더 씀)")
    k = sp.add_parser("pick"); k.add_argument("ep"); k.add_argument("pairs", nargs="+")
    v = sp.add_parser("video"); v.add_argument("ep")
    pf = sp.add_parser("profile"); pf.add_argument("--who", choices=["gon", "tofu", "both", "all"], default="all"); pf.add_argument("--cands", type=int, default=2); pf.add_argument("--force", action="store_true")
    cp = sp.add_parser("caption"); cp.add_argument("ep")
    nt = sp.add_parser("notify"); nt.add_argument("ep")
    rv = sp.add_parser("revise"); rv.add_argument("ep"); rv.add_argument("note")
    lg = sp.add_parser("log"); lg.add_argument("ep"); lg.add_argument("--summary", default="")
    a = p.parse_args(); {"script": cmd_script, "images": cmd_images, "pick": cmd_pick, "video": cmd_video, "revise": cmd_revise, "caption": cmd_caption, "notify": cmd_notify, "profile": cmd_profile, "log": cmd_log}[a.cmd](a)


if __name__ == "__main__":
    main()
