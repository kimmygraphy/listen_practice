"""활용형 음성 생성 (Google Cloud TTS).

data/conjugations.json의 활용형을 읽어 web/audio/forms/{동사ID}_{형태}.mp3로 저장한다.
- TTS에는 가나 읽기(reading)를 넣는다 → 한자 오독 방지
- natural=false인 조합은 건너뛴다
- 이미 있는 파일은 건너뛴다 → 중간에 끊겨도 다시 돌리면 이어서 생성

환경 변수
  GOOGLE_TTS_API_KEY  (필수) API 키. GitHub Secrets에서 주입
  TTS_VOICE           음성 이름 (기본: ja-JP-Chirp3-HD-Aoede)
  TTS_LIMIT           앞에서부터 동사 N개만 생성 (테스트용, 0 = 전체)
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "conjugations.json"
OUT_DIR = ROOT / "web" / "audio" / "forms"
ENDPOINT = "https://texttospeech.googleapis.com/v1/text:synthesize"


def synthesize(text: str, voice: str, key: str, retries: int = 8) -> bytes:
    body = json.dumps({
        "input": {"text": text},
        "voice": {"languageCode": "ja-JP", "name": voice},
        "audioConfig": {"audioEncoding": "MP3"},
    }).encode()
    req = urllib.request.Request(
        f"{ENDPOINT}?key={key}", data=body,
        headers={"Content-Type": "application/json"},
    )
    last = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                return base64.b64decode(json.load(res)["audioContent"])
        except urllib.error.HTTPError as e:
            # 429(요청 과다)·5xx는 잠깐 쉬고 재시도, 나머지(키 오류 등)는 바로 중단
            if e.code == 429 or e.code >= 500:
                last = e.code
                time.sleep(min(2 ** attempt, 60))  # 1, 2, 4 … 최대 60초
                continue
            raise RuntimeError(f"TTS 오류 {e.code}: {e.read().decode()[:300]}") from e
    raise RuntimeError(f"재시도 {retries}회 실패 (HTTP {last}): {text}")


def tts_form_text(v: dict, f: dict) -> str:
    """활용형 TTS 입력. いい의 よ-활용(よすぎる 등)은 가나만 주면 잘못 읽어서 良을 붙인다."""
    text = f["reading"]
    if v["verb"] == "いい" and text.startswith("よ"):
        text = "良" + text[1:]
    return text


def build_jobs(limit: int) -> list[tuple[str, Path]]:
    verbs = json.loads(DATA.read_text(encoding="utf-8"))
    if limit:
        verbs = verbs[:limit]
    jobs = []
    for v in verbs:
        for key, f in v["forms"].items():
            if not f["natural"]:
                continue
            path = OUT_DIR / f"{v['id']}_{key}.mp3"
            if not path.exists():
                jobs.append((tts_form_text(v, f), path))
    return jobs


def main() -> None:
    key = os.environ.get("GOOGLE_TTS_API_KEY")
    voice = os.environ.get("TTS_VOICE") or "ja-JP-Chirp3-HD-Aoede"
    limit = int(os.environ.get("TTS_LIMIT") or 0)

    jobs = build_jobs(limit)
    print(f"생성할 음성 {len(jobs)}개 · 음성 {voice} · 글자 수 {sum(len(t) for t, _ in jobs)}")
    if not key:
        print("GOOGLE_TTS_API_KEY가 없어 여기서 멈춤 (dry run)")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    failed: list[str] = []

    def run(job: tuple[str, Path]) -> None:
        text, path = job
        try:
            path.write_bytes(synthesize(text, voice, key))
        except RuntimeError as e:
            if "TTS 오류" in str(e):  # 키 오류 등은 계속해도 소용없으니 중단
                raise
            failed.append(text)  # 요청 과다로 실패한 건 건너뛰고 다음 실행 때 다시

    done = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in pool.map(run, jobs):
            done += 1
            if done % 100 == 0 or done == len(jobs):
                print(f"  {done}/{len(jobs)}")
    if failed:
        print(f"실패 {len(failed)}개 (다시 실행하면 이 파일들만 생성): {', '.join(failed[:20])}")
        sys.exit(1)
    print("완료")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        sys.exit(str(e))
