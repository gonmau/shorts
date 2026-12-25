"""무료 이미지→영상 (Hugging Face 공개 Space, Wan 2.2). 실패하면 None — 호출한 쪽은 정지 이미지로 진행한다.
한도(ZeroGPU 쿼터)에 걸리면 같은 실행 안에서는 더 시도하지 않는다."""
import os
import time
from pathlib import Path

SPACES = [s.strip() for s in os.environ.get("I2V_SPACES", "zerogpu-aoti/wan2-2-fp8da-aoti-faster").split(",") if s.strip()]
_dead = False
_clients = {}

NEG = "low quality, blurry, text, watermark, subtitles, deformed, extra limbs, modern cars, logo"



def _mk_client(sid):
    """HF_TOKEN 이 있으면 로그인해서 쓰고(최신: token=, 구버전: hf_token=), 없으면 익명."""
    from gradio_client import Client
    tok = os.environ.get("HF_TOKEN", "").strip()
    if not tok:
        return Client(sid, verbose=False)
    for kw in ("token", "hf_token"):
        try:
            return Client(sid, verbose=False, **{kw: tok})
        except TypeError:
            continue
    return Client(sid, verbose=False)

def animate(img_path, prompt, seconds, dest, tries=2):
    """img_path 의 이미지를 seconds(2~5) 초 영상으로. 성공하면 dest(Path), 아니면 None."""
    global _dead
    if _dead or os.environ.get("I2V_OFF") == "1":
        return None
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 20000:
        return dest
    from gradio_client import Client, handle_file
    secs = float(min(max(seconds, 2.0), 5.0))
    for sid in SPACES:
        for k in range(tries):
            try:
                c = _clients.get(sid) or _mk_client(sid)
                _clients[sid] = c
                t = time.time()
                res = c.predict(input_image=handle_file(str(img_path)), prompt=prompt, negative_prompt=NEG,
                                duration_seconds=secs, api_name="/generate_video")
                vid = None
                for x in (res if isinstance(res, (list, tuple)) else [res]):
                    if isinstance(x, dict):
                        x = x.get("video") or x.get("path")
                    if isinstance(x, str) and x.lower().endswith((".mp4", ".webm")) and os.path.exists(x):
                        vid = x
                if vid:
                    dest.write_bytes(Path(vid).read_bytes())
                    print(f"    [i2v] {sid} {time.time()-t:.0f}s -> {dest.name}", flush=True)
                    return dest
            except Exception as e:
                msg = str(e)
                print(f"    [i2v] {sid} 실패({k+1}/{tries}): {type(e).__name__} {msg[:140]}", flush=True)
                if "quota" in msg.lower() or "exceeded" in msg.lower() or "runs limit" in msg.lower():
                    _dead = True
                    return None
                time.sleep(5)
    return None
