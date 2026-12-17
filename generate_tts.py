"""
세계 문화 상식 쇼츠 - 무료 Neural TTS V2

gTTS 대신 edge-tts를 사용합니다.
실제 음성의 SentenceBoundary 타이밍도 함께 저장하여
build_video 단계에서 자막과 장면 전환을 실제 음성에 맞춥니다.

설치:
    pip install -U edge-tts

사용:
    python generate_tts.py --index 0
    python generate_tts.py --limit 5
    python generate_tts.py --limit 5 --force        (이미 만든 항목도 다시 생성)
    python generate_tts.py --timeout 60 --retries 3

음성:
    기본: ko-KR-SunHiNeural
    예:   ko-KR-InJoonNeural
          ko-KR-JiMinNeural
          ko-KR-SeoHyeonNeural

속도:
    기본 -3%. 쇼츠에서 너무 급하게 들리지 않도록 약간 느리게 설정했습니다.

v2 변경점:
    - 서버가 응답하지 않아도 무한 대기하지 않도록 타임아웃/재시도 추가
    - 항목별 진행 로그, 항목 하나 끝날 때마다 DB 즉시 저장
    - 실패 시 반쯤 만들어진 mp3가 남지 않도록 임시 파일 후 교체
    - 이미 TTS가 끝난 항목은 건너뜀 (--force로 재생성)
"""

import argparse
import asyncio
import json
import os
import re
import time
import unicodedata
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "facts_db.json"
AUDIO_DIR = BASE_DIR / "audio"

CONNECT_TIMEOUT = 15   # 서버 연결 대기(초)
RECEIVE_TIMEOUT = 45   # 데이터 수신 대기(초)


def log(msg=""):
    print(msg, flush=True)


def load_db():
    with open(DB_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_db(db):
    tmp = DB_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)
    tmp.replace(DB_PATH)


def safe_name(text):
    # 다른 스크립트(generate_visuals*.py, build_video)와 같은 방식으로 정규화
    text = unicodedata.normalize("NFKC", str(text)).strip()
    text = re.sub(r"\s+", " ", text)
    return re.sub(r'[<>:"/\\|?*]', "_", text).strip()


async def _synthesize(text, voice, rate, volume, pitch, audio_tmp):
    import edge_tts

    kwargs = dict(rate=rate, volume=volume, pitch=pitch, boundary="SentenceBoundary")
    try:
        communicate = edge_tts.Communicate(
            text, voice,
            connect_timeout=CONNECT_TIMEOUT,
            receive_timeout=RECEIVE_TIMEOUT,
            **kwargs,
        )
    except TypeError:
        # 구버전 edge-tts는 타임아웃 인자가 없음 (전체 타임아웃은 아래 wait_for가 담당)
        communicate = edge_tts.Communicate(text, voice, **kwargs)

    boundaries = []
    audio_bytes = 0

    with open(audio_tmp, "wb") as audio_file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_file.write(chunk["data"])
                audio_bytes += len(chunk["data"])
            elif chunk["type"] == "SentenceBoundary":
                boundaries.append({
                    "start": chunk["offset"] / 10_000_000,
                    "end": (chunk["offset"] + chunk["duration"]) / 10_000_000,
                    "text": chunk["text"].strip(),
                })

    if audio_bytes < 1000:
        raise RuntimeError(f"오디오가 비어 있습니다 ({audio_bytes} bytes)")

    return boundaries


EDGE_BROKEN = False  # 한 번 막히면(403 등) 이번 실행에서는 Edge를 다시 시도하지 않음
BROKEN = set()       # 이번 실행에서 실패한 엔진은 다시 시도하지 않음
DEFAULT_ORDER = "supertonic,edge,google,gtts"  # 환경변수 TTS_ORDER 로 바꿀 수 있음


def _edge(text, audio_path, voice, rate, volume, pitch, timeout, retries):
    """Edge TTS. 성공하면 문장 타이밍 목록을 돌려주고, 실패하면 예외를 던진다."""
    import edge_tts  # noqa: F401  (없으면 ImportError)

    audio_tmp = audio_path.with_suffix(".part")
    last_error = None
    for attempt in range(1, retries + 1):
        try:
            boundaries = asyncio.run(
                asyncio.wait_for(
                    _synthesize(text, voice, rate, volume, pitch, audio_tmp),
                    timeout=timeout,
                )
            )
            audio_tmp.replace(audio_path)  # 성공했을 때만 최종 파일로 교체
            return boundaries
        except asyncio.TimeoutError:
            last_error = f"{timeout}초 안에 응답이 없습니다 (서버 무응답)"
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"

        if audio_tmp.exists():
            try:
                audio_tmp.unlink()
            except OSError:
                pass

        if "403" in str(last_error) or "Handshake" in str(last_error):
            break  # 서버가 거부 중이라 재시도해도 소용없음
        if attempt < retries:
            wait = 5 * attempt
            log(f"    [재시도 {attempt}/{retries}] {last_error} -> {wait}초 후 다시 시도")
            time.sleep(wait)
    raise RuntimeError(last_error)


def generate_tts(text, audio_path, timing_path, voice, rate, volume, pitch,
                 timeout=90, retries=3):
    """엔진 순서대로 시도한다: Supertonic -> Edge -> Google(키가 있을 때) -> gTTS."""
    import os
    from tts_fallback import google_available, synthesize

    order = [e.strip() for e in os.environ.get("TTS_ORDER", DEFAULT_ORDER).split(",") if e.strip()]
    errors = []
    boundaries, used = None, None
    for engine in order:
        if engine in BROKEN:
            continue
        if engine == "google" and not google_available():
            continue
        try:
            log(f"    [음성 엔진] {engine}")
            if engine == "edge":
                boundaries = _edge(text, audio_path, voice, rate, volume, pitch, timeout, retries)
            else:
                boundaries = synthesize(text, audio_path, voice, rate, engine=engine)
            used = engine
            break
        except Exception as e:
            BROKEN.add(engine)
            errors.append(f"{engine}: {type(e).__name__}: {str(e)[:120]}")
            log(f"    [{engine} 실패] {str(e)[:150]} -> 다음 엔진으로")
    if boundaries is None:
        raise RuntimeError("모든 음성 엔진 실패 / " + " | ".join(errors))
    if used == "supertonic":
        lang = voice.split("-")[0].lower()
        voice = "supertonic-" + (os.environ.get(f"SUPERTONIC_VOICE_{lang.upper()}") or "default")
    elif used != "edge":
        voice = f"{used}-" + voice.split("-")[0]

    timing_data = {
        "voice": voice,
        "rate": rate,
        "volume": volume,
        "pitch": pitch,
        "sentences": boundaries,
    }
    with open(timing_path, "w", encoding="utf-8") as f:
        json.dump(timing_data, f, ensure_ascii=False, indent=2)

    return len(boundaries)


def main():
    parser = argparse.ArgumentParser(
        description="무료 Neural 한국어 TTS + 실제 발화 타이밍 생성"
    )
    parser.add_argument("--index", type=int, default=None)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--voice", default=os.environ.get("TTS_EDGE_VOICE") or "ko-KR-SunHiNeural",
                        help="Edge 음성 이름 (환경변수 TTS_EDGE_VOICE로도 지정)")
    parser.add_argument("--rate", default=os.environ.get("TTS_RATE") or "-3%",
                        help="말 속도. 예: -10%% / +8%% (환경변수 TTS_RATE로도 지정). Supertonic도 이 값을 따름")
    parser.add_argument("--volume", default="+0%")
    parser.add_argument("--pitch", default="+0Hz")
    parser.add_argument("--timeout", type=int, default=90,
                        help="항목당 최대 대기 시간(초). 기본 90")
    parser.add_argument("--retries", type=int, default=3,
                        help="항목당 재시도 횟수. 기본 3")
    parser.add_argument("--start", type=int, default=0,
                        help="이 번호 이후의 소재만 처리 (PC에서 이미 만든 옛 소재 건너뛰기)")
    parser.add_argument("--force", action="store_true",
                        help="이미 TTS가 끝난 항목도 다시 생성")
    args = parser.parse_args()

    AUDIO_DIR.mkdir(exist_ok=True)
    db = load_db()

    if args.index is not None:
        if args.index < 0 or args.index >= len(db):
            raise SystemExit(f"--index {args.index} 범위 오류")
        targets = [(args.index, db[args.index])]
    else:
        targets = []
        from common import priority_order
        for i in priority_order(db, range(len(db))):
            f = db[i]
            if i < args.start:
                continue
            if f.get("rap") or f.get("status") == "rejected":
                continue  # 랩 복제 소재는 랩 전용 흐름에서만 만든다(일반 제작에 섞이면 이미지가 없어 실패해 자리만 차지함)
            if f.get("video_path_v6"):
                continue  # 영상이 이미 만들어진 소재
            if f.get("status") not in ("scripted", "tts_done"):
                continue  # video_done 등 이미 영상까지 끝난 항목은 건너뜀
            if f.get("status_v6") == "video_done":
                continue  # PC에서 이미 영상을 만든 기존 소재도 건너뜀
            if f.get("review_needed") and not f.get("review_ok") and os.environ.get("HOLD_REVIEW", "1") != "0":
                continue  # 대본 점검 미통과 → 검수 전 제작 보류
            already = (
                f.get("status_tts_v2") == "done"
                and f.get("audio_path_v2")
                and Path(f["audio_path_v2"]).exists()
            )
            if already and not args.force:
                continue
            targets.append((i, f))
            if len(targets) >= args.limit:
                break

    if not targets:
        log("처리할 소재가 없습니다. (대본이 있고 TTS가 아직 안 된 항목이 없음)")
        return

    log(f"TTS V2 대상: {len(targets)}개")
    log(f"voice: {args.voice}")
    log(f"rate:  {args.rate}")
    log(f"timeout: {args.timeout}초 / retries: {args.retries}")

    ok = 0
    for n, (idx, fact) in enumerate(targets, start=1):
        country = fact.get("country", "Unknown")
        try:
            import series
            if series.stamp(db, idx):
                save_db(db)
                log(f"  시리즈 문장 추가: {series.NAME} #{fact.get('series_no')}")
        except Exception as e:
            log(f"  시리즈 문장 건너뜀: {e}")
        text = fact.get("narration", "").strip()
        if fact.get("rap") and text:
            from rap_short import tts_text      # 랩: Yo/Yeah 를 읽게 하고 숫자를 또박또박 (자막 원문은 rap_short align 이 복원)
            text = "\n".join(tts_text(l) for l in text.split("\n"))

        log(f"\n[{n}/{len(targets)}] {idx:04d} {country} - 생성 중 ({len(text)}자)...")

        if not text:
            log(f"  실패: {idx} / narration 없음")
            continue

        name = safe_name(country)
        audio_path = AUDIO_DIR / f"{idx:04d}_{name}_v2.mp3"
        timing_path = AUDIO_DIR / f"{idx:04d}_{name}_v2_timing.json"

        started = time.time()
        try:
            count = generate_tts(
                text=text,
                audio_path=audio_path,
                timing_path=timing_path,
                voice=args.voice,
                rate=args.rate,
                volume=args.volume,
                pitch=args.pitch,
                timeout=args.timeout,
                retries=args.retries,
            )

            fact["audio_path_v2"] = str(audio_path)
            fact["timing_path_v2"] = str(timing_path)
            fact["tts_voice_v2"] = args.voice
            fact["status_tts_v2"] = "done"
            save_db(db)  # 항목마다 즉시 저장 (중간에 중지해도 진행분 보존)
            ok += 1

            log(f"  완료: {idx} / {country} ({time.time() - started:.1f}초)")
            log(f"    audio: {audio_path}")
            log(f"    timing: {timing_path}")
            log(f"    sentence boundaries: {count}")
            try:
                from tts_fallback import _duration
                dur = _duration(audio_path)
                log(f"    음성 길이: {dur:.1f}초 / 음성: {json.load(open(timing_path, encoding='utf-8')).get('voice')} / 속도: {args.rate}")
                if dur > 58:
                    log("    [주의] 58초를 넘습니다. 쇼츠 1분 제한이 있으니 속도를 올리거나 대본을 줄이세요.")
            except Exception:
                pass
            if count == 0:
                log("    [주의] 문장 타이밍이 0개입니다. 영상 제작 시 글자 수 비례로 대체됩니다.")

        except Exception as e:
            log(f"  실패: {idx} / {country} / {e}")

    log(f"\n완료: {ok}/{len(targets)}")
    log(f"DB: {DB_PATH}")


if __name__ == "__main__":
    main()
