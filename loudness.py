"""영상 음량을 일정하게 맞춘다 (EBU R128 loudnorm 2패스, 기본 -14 LUFS = 유튜브 기준). 영상은 그대로 복사하고 소리만 다시 인코딩한다.
환경변수: LOUDNORM=off 로 끄기, LOUDNORM_I (기본 -14), LOUDNORM_TP (기본 -1.5 dBTP), LOUDNORM_LRA (기본 11)."""
import json, os, re, shutil, subprocess, sys
from pathlib import Path


def _exe():
    return shutil.which("ffmpeg") or "ffmpeg"


def enabled():
    return os.environ.get("LOUDNORM", "on").strip().lower() not in ("off", "0", "false", "no")


def measure(path, i=-14.0, tp=-1.5, lra=11.0):
    """1패스: 현재 음량 측정. 실패하면 None"""
    r = subprocess.run([_exe(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", f"loudnorm=I={i}:TP={tp}:LRA={lra}:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
        return {k: float(d[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
    except Exception:
        return None


def normalize(path, i=None, tp=None, lra=None):
    """path 의 소리를 목표 음량으로 맞춰 같은 파일에 덮어쓴다. 무음·측정 실패면 건드리지 않고 False."""
    if not enabled():
        return False
    path = Path(path)
    i = float(i if i is not None else os.environ.get("LOUDNORM_I", "-14")); tp = float(tp if tp is not None else os.environ.get("LOUDNORM_TP", "-1.5"))
    lra = float(lra if lra is not None else os.environ.get("LOUDNORM_LRA", "11"))
    m = measure(path, i, tp, lra)
    if not m or m["input_i"] < -60:
        print(f"  (음량 맞춤 건너뜀: 측정 불가/무음) {path.name}")
        return False
    flt = (f"loudnorm=I={i}:TP={tp}:LRA={lra}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
           f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    tmp = path.with_name(path.stem + "_ln" + path.suffix)
    r = subprocess.run([_exe(), "-y", "-v", "error", "-i", str(path), "-map", "0:v", "-map", "0:a", "-c:v", "copy", "-af", flt, "-ar", "44100", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 1000:
        print(f"  (음량 맞춤 실패, 원본 유지) {r.stderr[-150:]}")
        tmp.unlink(missing_ok=True)
        return False
    os.replace(tmp, path)
    print(f"  음량 맞춤: {m['input_i']:.1f} -> {i:.0f} LUFS · {path.name}")
    return True


if __name__ == "__main__":
    for p in sys.argv[1:]:
        normalize(p)
