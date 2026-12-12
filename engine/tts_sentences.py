"""문장 음성 생성 (Google Cloud TTS).

모드
  test : 비교용 샘플 20문장을 '한자 그대로(text)'와 '가나 읽기(reading)' 두 방식으로 만든다
         → web/audio/test/{문장ID}_{text|reading}.mp3 + web/data/tts_test.json
  full : Sonnet 문장 전체를 정한 방식으로 만든다 → web/audio/sentences/{문장ID}.mp3

환경 변수
  GOOGLE_TTS_API_KEY  (필수)
  TTS_VOICE           음성 이름 (기본: ja-JP-Chirp3-HD-Aoede)
  TTS_MODE            test | full (기본 test)
  TTS_INPUT           full 모드에서 TTS에 넣을 것: text | reading (기본 text)
  TTS_LIMIT           full 모드에서 앞에서부터 N문장만 (0 = 전체)
  TTS_REDO            다시 만들 음성 ID를 쉼표로 (예: s00128,v001_chau) → 지우고 새로 생성
                      (앱의 🚩 신고 목록을 그대로 붙여넣으면 된다)
"""
from __future__ import annotations

import json
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import build_web
from tts import synthesize, tts_form_text

ROOT = Path(__file__).resolve().parent.parent
SENTENCES = ROOT / "data" / "sentences.json"
MODEL = "claude-sonnet-5-5"

# 한자 입력에서 TTS가 대화체와 다르게 읽는 단어 → 가나로 바꿔서 넣는다 (明日를 あす로 읽는 문제)
FIX_READING = {"明日": "あした"}
IIYO_ID = "a020"  # いい: よかった·よすぎる 같은 よ-활용을 가나로만 주면 TTS가 잘못 읽는다


def tts_input(s: dict, source: str) -> str:
    if source == "reading":
        return s["reading"]
    text = s["text"]
    a, b = s["target"]
    if s["verb_id"] == IIYO_ID and text[a:b].startswith("よ"):  # 人がよすぎる → 人が良すぎる (읽기는 같고 오독만 막음)
        text = text[:a] + "良" + text[a + 1:]
    for kanji, kana in FIX_READING.items():
        text = text.replace(kanji, kana)
    return text


# 읽기가 헷갈리기 쉬운 한자 → 테스트 샘플에 꼭 섞는다
TRICKY = ["明日", "今日", "今", "方", "行った", "一日", "上手", "大人", "何", "辛い", "家"]


def pick_test_sample(sentences: list[dict], n: int = 20) -> list[dict]:
    rng = random.Random(42)
    tricky = [s for s in sentences if any(t in s["text"] for t in TRICKY)]
    katakana = [s for s in sentences if any("ァ" <= ch <= "ヺ" for ch in s["text"])]
    picked: list[dict] = []
    for pool, k in ((tricky, 10), (katakana, 4), (sentences, n)):
        for s in rng.sample(pool, min(k, len(pool))):
            if s not in picked and len(picked) < n:
                picked.append(s)
    return picked


def run_jobs(jobs: list[tuple[str, Path]], voice: str, key: str) -> None:
    failed: list[str] = []

    def run(job: tuple[str, Path]) -> None:
        text, path = job
        try:
            path.write_bytes(synthesize(text, voice, key))
        except RuntimeError as e:
            if "TTS 오류" in str(e):
                raise
            failed.append(text)

    done = 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in pool.map(run, jobs):
            done += 1
            if done % 200 == 0 or done == len(jobs):
                print(f"  {done}/{len(jobs)}", flush=True)
    if failed:
        print(f"실패 {len(failed)}개 (다시 실행하면 이 파일들만 생성)")
        sys.exit(1)


def redo_jobs(ids: list[str], sentences: list[dict], source: str) -> list[tuple[str, Path]]:
    """신고된 음성을 지우고 다시 만들 작업 목록. s로 시작하면 문장, 동사ID_형태면 활용형."""
    by_id = {s["id"]: s for s in sentences}
    conj = {v["id"]: v for v in json.loads((ROOT / "data" / "conjugations.json").read_text(encoding="utf-8"))}
    jobs = []
    for i in ids:
        if i in by_id:
            jobs.append((tts_input(by_id[i], source), ROOT / "web" / "audio" / "sentences" / f"{i}.mp3"))
        elif "_" in i and i.split("_", 1)[0] in conj:
            vid, form = i.split("_", 1)
            f = conj[vid]["forms"].get(form)
            if f:
                jobs.append((tts_form_text(conj[vid], f), ROOT / "web" / "audio" / "forms" / f"{i}.mp3"))
                continue
            print(f"모르는 ID 건너뜀: {i}")
        else:
            print(f"모르는 ID 건너뜀: {i}")
    return jobs


def main() -> None:
    key = os.environ.get("GOOGLE_TTS_API_KEY")
    voice = os.environ.get("TTS_VOICE") or "ja-JP-Chirp3-HD-Aoede"
    mode = os.environ.get("TTS_MODE") or "test"
    source = os.environ.get("TTS_INPUT") or "text"
    limit = int(os.environ.get("TTS_LIMIT") or 0)

    sentences = [s for s in json.loads(SENTENCES.read_text(encoding="utf-8")) if s.get("model") == MODEL]

    redo = [x.strip() for x in (os.environ.get("TTS_REDO") or "").split(",") if x.strip()]

    if redo:
        jobs = redo_jobs(redo, sentences, source)
        out = ROOT / "web" / "audio" / "sentences"
    elif mode == "test":
        out = ROOT / "web" / "audio" / "test"
        sample = pick_test_sample(sentences)
        jobs = [(s[src], out / f"{s['id']}_{src}.mp3") for s in sample for src in ("text", "reading")]
        meta = ROOT / "web" / "data" / "tts_test.json"
        meta.parent.mkdir(parents=True, exist_ok=True)
        meta.write_text(json.dumps(sample, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        out = ROOT / "web" / "audio" / "sentences"
        if limit:
            sentences = sentences[:limit]
        jobs = [(tts_input(s, source), out / f"{s['id']}.mp3") for s in sentences]

    if not redo:
        jobs = [j for j in jobs if not j[1].exists()]  # 이미 있는 건 건너뛴다 (다시 만들기는 덮어씀)
    else:
        mode = f"다시 만들기 {len(jobs)}개"
    print(f"모드 {mode} · 생성할 음성 {len(jobs)}개 · 글자 수 {sum(len(t) for t, _ in jobs)}", flush=True)
    if not key:
        print("GOOGLE_TTS_API_KEY가 없어 여기서 멈춤 (dry run)")
        return
    out.mkdir(parents=True, exist_ok=True)
    run_jobs(jobs, voice, key)
    if mode != "test":
        build_web.main()  # 새 문장이 화면에 나오도록 웹용 문장 파일도 다시 만든다
    print("완료")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        sys.exit(str(e))
