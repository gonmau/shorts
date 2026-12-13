# -*- coding: utf-8 -*-
"""심층편(롱폼) 장면 이미지를 저장소(deep_img/)에 보관해 어디서든(GitHub Actions·내 PC UI) 이어서 쓰게 한다.
  python deep_persist.py save [소재번호]     deep_cache -> deep_img (JPEG 압축)
  python deep_persist.py restore [소재번호]  deep_img -> deep_cache (없는 장면만)
  python deep_persist.py status              소재·섹션별 이미지 진행 현황
  python deep_persist.py pull <owner/repo>   GitHub 에서 deep_img 최신본 받기 (GITHUB_TOKEN 필요 시 사용)"""
import json, os, re, shutil, sys, io
from pathlib import Path

BASE = Path(__file__).resolve().parent
CACHE = BASE / "deep_cache"
STORE = BASE / "deep_img"
MAXSIDE, QUALITY = 1400, 88
_SC = re.compile(r"^scene_(\d+)\.(png|jpg|jpeg|webp)$", re.I)


def _srcs(root, src):
    if not root.exists():
        return []
    return [p for p in sorted(root.iterdir()) if p.is_dir() and p.name.isdigit() and (src is None or p.name == str(src))]


def save(src=None):
    from PIL import Image
    n = 0
    for sd in _srcs(CACHE, src):
        for pd in sorted(p for p in sd.iterdir() if p.is_dir() and p.name.isdigit()):
            vis = pd / "visuals"
            if not vis.exists():
                continue
            dst = STORE / sd.name / pd.name
            dst.mkdir(parents=True, exist_ok=True)
            for f in sorted(vis.iterdir()):
                m = _SC.match(f.name)
                if not m:
                    continue
                out = dst / f"scene_{int(m.group(1)):02d}.jpg"
                if out.exists() and out.stat().st_mtime >= f.stat().st_mtime:
                    continue
                try:
                    im = Image.open(f).convert("RGB")
                    if max(im.size) > MAXSIDE:
                        im.thumbnail((MAXSIDE, MAXSIDE))
                    im.save(out, "JPEG", quality=QUALITY, optimize=True)
                    n += 1
                except Exception as e:
                    print(f"  [deep_img] {f} 건너뜀: {type(e).__name__}: {e}")
            try:
                meta = json.loads((pd / "meta.json").read_text(encoding="utf-8"))
                (dst / "meta.json").write_text(json.dumps({"queries": meta.get("queries") or []}, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
    print(f"deep_img 저장: 새 이미지 {n}장")
    return n


def restore(src=None):
    n = 0
    for sd in _srcs(STORE, src):
        for pd in sorted(p for p in sd.iterdir() if p.is_dir() and p.name.isdigit()):
            vis = CACHE / sd.name / pd.name / "visuals"
            vis.mkdir(parents=True, exist_ok=True)
            for f in pd.glob("scene_*.jpg"):
                m = _SC.match(f.name)
                if not m:
                    continue
                if any((vis / f"scene_{int(m.group(1)):02d}.{e}").exists() for e in ("png", "jpg")):
                    continue
                shutil.copy2(f, vis / f.name)
                n += 1
            meta_dst = CACHE / sd.name / pd.name / "meta.json"
            if not meta_dst.exists() and (pd / "meta.json").exists():
                try:
                    q = json.loads((pd / "meta.json").read_text(encoding="utf-8")).get("queries") or []
                    meta_dst.write_text(json.dumps({"queries": q, "tts_hash": "", "audio": "", "timing": ""}, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
    print(f"deep_img 복원: {n}장")
    return n


def status():
    """-> [{'src', 'topic', 'sections': [{'part','title','have','need'}], 'have','need'}]"""
    try:
        deep = json.loads((BASE / "deep_db.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    try:
        db = json.loads((BASE / "facts_db.json").read_text(encoding="utf-8"))
    except Exception:
        db = []
    out = []
    for k, d in deep.items():
        if not str(k).isdigit() or not isinstance(d, dict):
            continue
        secs = []
        for p, s in enumerate(d.get("sections") or [], 1):
            need = min(10, len([q for q in (s.get("image_queries") or []) if q])) or 10
            have = set()
            for root, sub in ((STORE, ""), (CACHE, "visuals")):
                base = root / str(k) / str(p) / sub if sub else root / str(k) / str(p)
                if base.exists():
                    have |= {int(m.group(1)) for f in base.iterdir() for m in [_SC.match(f.name)] if m}
            secs.append({"part": p, "title": s.get("title", ""), "have": min(len([h for h in have if h <= need]), need), "need": need})
        topic = ""
        try:
            topic = db[int(k)].get("topic", "")
        except Exception:
            pass
        out.append({"src": int(k), "topic": topic, "sections": secs, "have": sum(x["have"] for x in secs), "need": sum(x["need"] for x in secs)})
    return out


def pull(repo, token=""):
    """GitHub 의 deep_img 중 내 PC에 없는 파일만 받는다"""
    import urllib.request
    hdr = {"Accept": "application/vnd.github+json", **({"Authorization": "Bearer " + token} if token else {})}

    def get(url, raw=False):
        req = urllib.request.Request(url, headers=hdr if not raw else {**hdr, "Accept": "application/vnd.github.raw"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    tree = json.loads(get(f"https://api.github.com/repos/{repo}/git/trees/main?recursive=1"))
    n = 0
    for t in tree.get("tree", []):
        p = t.get("path", "")
        if t.get("type") == "blob" and p.startswith("deep_img/"):
            dst = BASE / p
            if dst.exists():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(get(f"https://api.github.com/repos/{repo}/contents/{p}", raw=True))
            n += 1
    print(f"deep_img 받음: {n}개")
    return n


if __name__ == "__main__":
    a = sys.argv[1:] or ["status"]
    if a[0] == "save":
        save(a[1] if len(a) > 1 else None)
    elif a[0] == "restore":
        restore(a[1] if len(a) > 1 else None)
    elif a[0] == "pull":
        pull(a[1], os.environ.get("GITHUB_TOKEN", ""))
    else:
        for s in status():
            print(f"{s['src']} {s['topic']}: {s['have']}/{s['need']}")
            for x in s["sections"]:
                print(f"   {x['part']}. {x['title']}: {x['have']}/{x['need']}")
