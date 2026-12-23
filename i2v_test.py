"""무료 이미지→영상 시험: Hugging Face 공개 Space(gradio)를 찾아 시험 이미지 한 장을 영상으로 바꿔 본다.
결과: i2v_out/*.mp4, i2v_out/report.md"""
import json, os, sys, time, traceback
from pathlib import Path
import requests

OUT = Path("i2v_out"); OUT.mkdir(exist_ok=True)
PROMPT_IMG = "photorealistic historic grey light cruiser warship sailing in rough cold South Atlantic ocean, overcast sky, 1980s, documentary photo"
PROMPT_VID = "the warship slowly sails forward through rough waves, camera slowly pushes in, cold overcast sky, realistic documentary footage"
rep = []


def log(*a):
    s = " ".join(str(x) for x in a); print(s, flush=True); rep.append(s)


def make_image():
    import ai_images
    dest = OUT / "test.jpg"
    ok = ai_images.generate_one(PROMPT_IMG, dest)
    log("시험 이미지:", bool(ok), dest.exists())
    return dest if dest.exists() else None


def find_spaces():
    seen = []
    for q in ("wan2.2 image to video", "wan 2.2 i2v", "ltx video image to video", "image to video fast", "wan2-2-fast"):
        try:
            r = requests.get("https://huggingface.co/api/spaces", params={"search": q, "sort": "likes", "direction": -1, "limit": 12, "filter": "gradio"}, timeout=30)
            for s in r.json():
                st = (s.get("runtime") or {}).get("stage", "")
                if s["id"] not in [x[0] for x in seen] and st in ("RUNNING", ""):
                    seen.append((s["id"], s.get("likes", 0), st))
        except Exception as e:
            log("검색 실패", q, str(e)[:80])
    seen.sort(key=lambda x: -x[1])
    return seen[:10]


def try_space(sid, img):
    from gradio_client import Client, handle_file
    c = Client(sid, verbose=False)
    api = c.view_api(return_format="dict")
    eps = (api.get("named_endpoints") or {})
    for name, ep in eps.items():
        params = ep.get("parameters") or []
        names = [p.get("parameter_name") for p in params]
        img_p = next((p for p in params if "image" in (p.get("parameter_name", "") + p.get("label", "")).lower() and "file" in str(p.get("python_type", {})).lower() + str(p.get("type", {})).lower()), None)
        txt_p = next((p for p in params if "prompt" in (p.get("parameter_name", "") + p.get("label", "")).lower() and "negative" not in (p.get("parameter_name", "") + p.get("label", "")).lower()), None)
        if not (img_p and txt_p):
            continue
        kw = {}
        for p in params:
            n = p["parameter_name"]
            if p is img_p: kw[n] = handle_file(str(img))
            elif p is txt_p: kw[n] = PROMPT_VID
            elif p.get("parameter_has_default"): kw[n] = p.get("parameter_default")
        log(f"  호출 {sid} {name} 인자={list(kw)}")
        t = time.time()
        res = c.predict(api_name=name, **kw)
        log(f"  완료 {time.time()-t:.0f}s 결과형식={type(res).__name__}")
        return res
    log("  (이미지+프롬프트 엔드포인트 없음)", list(eps)[:5])
    return None


def main():
    img = make_image()
    if not img:
        return
    sp = find_spaces()
    log("후보 Space:", sp)
    got = 0
    for sid, likes, st in sp:
        if got >= 2: break
        log(f"=== {sid} (♥{likes})")
        try:
            res = try_space(sid, img)
            path = None
            def walk(x):
                nonlocal path
                if isinstance(x, str) and x.lower().endswith((".mp4", ".webm")) and os.path.exists(x): path = x
                elif isinstance(x, dict): [walk(v) for v in x.values()]
                elif isinstance(x, (list, tuple)): [walk(v) for v in x]
            walk(res)
            if path:
                dst = OUT / (sid.replace("/", "__") + ".mp4"); dst.write_bytes(Path(path).read_bytes()); got += 1
                log("  저장:", dst, dst.stat().st_size // 1024, "KB")
        except Exception as e:
            log("  실패:", type(e).__name__, str(e)[:200])
    (OUT / "report.md").write_text("\n".join(rep), encoding="utf-8")


main()
