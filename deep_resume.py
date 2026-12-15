# -*- coding: utf-8 -*-
"""deep_queue.json 의 심층편 소재 중 아직 영상이 안 나온 첫 소재를 GitHub Actions 롱폼으로 이어서 돌린다.
이미지 한도(429)로 멈춘 소재를 한도가 풀릴 때마다 자동으로 이어 만들기 위한 것 (워크플로: culture-longform-resume.yml)"""
import json, os, subprocess, sys
from pathlib import Path
B = Path(__file__).resolve().parent


def done(src):
    try:
        db = json.loads((B / "longform_db.json").read_text(encoding="utf-8"))
    except Exception:
        return False
    return any(isinstance(x, dict) and x.get("deep_of") == src and x.get("youtube_id") for x in db)


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout.strip()


def main():
    q = json.loads((B / "deep_queue.json").read_text(encoding="utf-8"))
    todo = [s for s in q if not done(int(s))]
    if not todo:
        print("대기 중인 심층편 없음")
        return
    src = int(todo[0])
    busy = sh("gh", "run", "list", "--workflow", "culture-longform.yml", "--json", "status", "--jq", '[.[]|select(.status=="in_progress" or .status=="queued")]|length')
    if busy not in ("", "0"):
        print("롱폼이 이미 실행 중 - 건너뜀")
        return
    deep = json.loads((B / "deep_db.json").read_text(encoding="utf-8")).get(str(src)) or {}
    n = len(deep.get("sections") or []) or 8
    repo = os.environ.get("GH_REPO") or os.environ.get("GITHUB_REPOSITORY", "gonmau/shorts")
    ins = {"mode": "manual", "indexes": str(src), "deep": "true", "sections": str(n), "minutes": "7", "preview": "off", "fill_images": "true", "clips": "false", "upload": "true"}
    args = ["gh", "api", "-X", "POST", f"repos/{repo}/actions/workflows/culture-longform.yml/dispatches", "-f", "ref=main"] + sum([["-f", f"inputs[{k}]={v}"] for k, v in ins.items()], [])
    print("이어서 실행:", src)
    r = subprocess.run(args, capture_output=True, text=True)
    print(r.stdout, r.stderr)
    sys.exit(r.returncode)


main()
