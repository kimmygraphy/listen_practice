"""문장 풀 생성 + 검증 (Phase 2).

동사 × 활용형 × 레벨마다 LLM(Claude)으로 예문을 만들고, 규칙으로 검증해
통과한 문장만 data/sentences.json에 저장한다. 탈락한 문장은
data/sentences_rejected.json에 이유와 함께 남긴다.

- LLM 호출은 (동사, 레벨)마다 활용형 7개씩 묶어서 한다 (응답이 너무 길면 느리고 잘림)
- 이미 문장이 충분한 조합은 건너뛴다 → 다시 돌리면 빈 곳만 채움
- 문장마다 만든 모델을 기록한다 → 같은 파일 안에서 모델별 비교 가능 (모델마다 따로 채움)

환경 변수
  ANTHROPIC_API_KEY  (필수)
  LLM_MODEL          모델 (기본: claude-haiku-5-5)
  SENT_LIMIT         앞에서부터 동사 N개만 (테스트용, 0 = 전체)
  SENT_PER_FORM      활용형마다 문장 수 (기본 3)
  SENT_BATCH         1이면 Batch API로 한꺼번에 보냄 (비용 절반, 결과는 보통 1시간 안에). 기본 1

단어 문장이 다 채워져 있으면 문형 문장(patterns.py, 문형마다 30문장)만 새로 만든다.

data/bad_sentences.txt에 적힌 문장 ID(앱의 📝 신고 목록)는 문장 풀에서 빼고,
그 자리를 새 문장으로 채운다. 뺀 문장은 탈락 목록에 "신고: 문장 어색함"으로 남는다.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import random
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from patterns import PATTERN_NOTES, PATTERNS

ROOT = Path(__file__).resolve().parent.parent
CONJ = ROOT / "data" / "conjugations.json"
OUT = ROOT / "data" / "sentences.json"
REJECTED = ROOT / "data" / "sentences_rejected.json"
BAD = ROOT / "data" / "bad_sentences.txt"
API = "https://api.anthropic.com/v1/messages"
CHUNK = 7  # 호출 한 번에 넣을 활용형 수
DEFAULT_MODEL = "claude-sonnet-5-5"
WORKERS = 3  # 동시에 보내는 요청 수

# 레벨별 규칙: 길이는 문장부호를 뺀 글자 수
LEVELS = {
    "N5": {"min": 6, "max": 25, "rule": (
        "절 1개짜리 짧은 문장. N5 단어만 사용. 기본은 です/ます체지만, "
        "목표 형태가 반말 형태(た형, ない형 등)면 반말로. 목표 형태는 문장 끝이나 から/て 앞에.")},
    "N3": {"min": 15, "max": 45, "rule": (
        "절 2~3개짜리 문장. N3 이하 단어 사용. から, けど, のに, ので, たら, 명사 수식절 등을 활용. "
        "목표 형태가 문장 끝이 아니라 중간에 오는 문장을 절반 이상 섞을 것. 반말과 존댓말을 섞을 것.")},
}

FORM_RULES = (
    "- ます형·권유(ましょう)는 존댓말 문장에서만.\n"
    "- 명령·금지는 반말 대화나 「」 인용 안에서만.\n"
    "- 축약형(ちゃう·とく·なきゃ)과 진행(てる)은 반말 대화체로만.\n"
    "- 가능형과 수동형이 같은 소리(예: 食べられる)면 문맥으로 어느 쪽인지 분명하게.\n"
    "- 사역수동은 억지로 하게 되는 상황으로."
)

PUNCT = re.compile(r"[\s、。！？!?「」『』（）()…・ー〜,.]")
KANA = re.compile(r"^[ぁ-ゟ゠-ヿー、。！？!?「」『』（）()…・〜\s0-9０-９]+$")  # 히라가나·가타카나·숫자

# 그 자체가 다시 활용되는 형태 (行かされる → 行かされた 등)는 어간 + 이 어미들도 인정
ICHIDAN_ENDINGS = ["なかった", "ました", "ません", "ちゃった", "ちゃう", "ない", "ます", "たら",
                   "れば", "そう", "る", "た", "て"]
FLEX = {
    "potential": ICHIDAN_ENDINGS, "passive": ICHIDAN_ENDINGS, "causative": ICHIDAN_ENDINGS,
    "causative_passive": ICHIDAN_ENDINGS, "progressive": ICHIDAN_ENDINGS,
    "chau": ["った", "って", "う"], "toku": ["いた", "いて", "く"],
    "sugiru": ICHIDAN_ENDINGS,  # 형용사 高すぎる → 高すぎた 등
}


def find_target(text: str, form: str, surface: str) -> tuple[int, int] | None:
    """목표 형태의 위치. 다시 활용되는 형태는 어간 + 허용 어미로 찾는다."""
    if form in FLEX:
        stem = surface[:-1]
        i = text.find(stem)
        if i >= 0 and text.count(stem) == 1:
            rest = text[i + len(stem):]
            for end in FLEX[form]:  # 긴 어미부터
                if rest.startswith(end):
                    return i, i + len(stem) + len(end)
        return None
    if text.count(surface) != 1:
        return None
    i = text.find(surface)
    return i, i + len(surface)


def forms_for(verb: dict, level: str) -> list[tuple[str, dict]]:
    """이 레벨 문장에 넣을 활용형. N5 문장에는 N5 형태만, N3 문장에는 전부."""
    return [(k, f) for k, f in verb["forms"].items()
            if f["natural"] and (level == "N3" or f["level"] == "N5")]


def levels_for(verb: dict) -> list[str]:
    return ["N5", "N3"] if verb["level"] == "N5" else ["N3"]


ADJ_RULES = (
    "- な형용사 사전형(～だ)은 반말 문장 끝에서. 명사를 꾸밀 때 쓰는 ～な 형태로 바꾸지 마.\n"
    "- 정중형(～です)은 존댓말 문장에서만.\n"
    "- 부사형(～く/～に)은 동사를 꾸미는 자리에서 (예: 早く起きる, 静かに話す, 高くなる)."
)


def build_prompt(verb: dict, level: str, forms: list[tuple[str, dict, int]]) -> str:
    """forms: (형태 키, 활용형, 필요한 문장 수)"""
    is_adj = verb.get("pos") == "adj"
    pos = ("い형용사" if verb.get("kind") == "i" else "な형용사") if is_adj else "동사"
    form_lines = "\n".join(f'- {k}: 「{f["surface"]}」({f["label"]}) × {need}개' for k, f, need in forms)
    return f"""일본어 청해 연습 앱에 쓸 예문을 만들어줘.

{pos}: {verb['verb']}({verb['reading']}) — {verb['meaning']}
레벨: {level}
레벨 규칙: {LEVELS[level]['rule']}

아래 활용형마다 적힌 개수만큼 예문을 만들어줘. 각 예문에는 목표 형태를 **적힌 글자 그대로** 정확히 한 번 넣어야 해
(같은 단어의 다른 활용형은 넣지 마). 상황과 화제는 일상, 학교, 회사, 가게, 여행 등으로 다양하게.
{form_lines}

형태별 제약:
{ADJ_RULES if is_adj else FORM_RULES}

출력은 JSON 배열만. 설명이나 코드 블록 없이. 각 원소는:
{{"form": "형태 키", "text": "일본어 문장", "reading": "문장 전체의 읽기 (한자는 히라가나로, 외래어는 가타카나 그대로, 문장부호는 유지)", "ko": "자연스러운 한국어 번역"}}"""


# 예문 생성엔 생각 단계가 필요 없다 (토큰을 다 써버림). 모델마다 끄는 값이 달라서,
# "disabled"를 거절하면 그 모델은 "between_tools"로 기억해 두고 다시 보낸다.
THINKING_OFF: dict[str, str] = {}


def thinking_for(model: str) -> str:
    """Batch는 거절당해도 바로 다시 보낼 수 없어서, 알려진 값을 미리 정해 둔다."""
    if model in THINKING_OFF:
        return THINKING_OFF[model]
    return "between_tools" if ("sonnet" in model or "opus" in model) else "disabled"


def parse_items(text: str) -> list[dict]:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    return json.loads(text)


def call_llm(prompt: str, key: str, model: str, retries: int = 6) -> list[dict]:
    for attempt in range(retries):
        sent = THINKING_OFF.get(model, "disabled")
        body = json.dumps({
            "model": model, "max_tokens": 16000,
            "thinking": {"type": sent},
            "messages": [{"role": "user", "content": prompt}],
        }).encode()
        req = urllib.request.Request(API, data=body, headers={
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json",
        })
        try:
            with urllib.request.urlopen(req, timeout=300) as res:
                data = json.load(res)
            # 응답 블록 중 text 타입만 모은다 (앞에 thinking 같은 다른 블록이 올 수 있음)
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            if not text:
                kinds = [b.get("type") for b in data.get("content", [])]
                raise RuntimeError(f"응답에 텍스트 없음 (블록 {kinds}, stop_reason {data.get('stop_reason')})")
            text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
            return json.loads(text)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 529):
                time.sleep(min(2 ** attempt * 2, 60))
                continue
            msg = e.read().decode()
            if e.code == 400 and "between_tools" in msg and sent == "disabled":
                # 동시에 보낸 다른 요청이 먼저 알아냈어도, 이 요청은 다시 보내야 한다
                THINKING_OFF[model] = "between_tools"
                continue
            raise RuntimeError(f"API 오류 {e.code}: {msg[:300]}") from e
        except json.JSONDecodeError:
            time.sleep(2)  # 형식이 깨진 응답 → 다시 요청
        except (urllib.error.URLError, TimeoutError):
            time.sleep(min(2 ** attempt * 2, 60))  # 네트워크 끊김·시간 초과 → 다시 요청
    raise RuntimeError("재시도 횟수 초과")


def validate(item: dict, verb: dict, level: str, allowed: dict) -> tuple[dict | None, str]:
    """통과하면 (정리된 문장, ""), 탈락하면 (None, 이유)."""
    form = item.get("form")
    text, reading, ko = (item.get(k, "").strip() for k in ("text", "reading", "ko"))
    if form not in allowed:
        return None, "목록에 없는 형태"
    if not (text and reading and ko):
        return None, "빈 항목"
    f = allowed[form]
    span = find_target(text, form, f["surface"])
    if span is None:
        return None, "목표 형태 없음 또는 중복"
    length = len(PUNCT.sub("", text))
    if not LEVELS[level]["min"] <= length <= LEVELS[level]["max"]:
        return None, f"길이 {length}자"
    if not KANA.match(reading):
        return None, "읽기에 가나 아닌 글자"
    want = f["reading"][:-1] if form in FLEX else f["reading"]
    if want not in reading:
        return None, "읽기에 목표 형태 없음"
    return {
        "verb_id": verb["id"], "form": form, "level": level,
        "text": text, "reading": reading, "ko": ko,
        "target": list(span),
    }, ""


def load(path: Path) -> list:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


# ---------- 문형 ----------
PATTERN_PER = 30    # 문형마다 문장 수
PATTERN_CHUNK = 15  # 호출 한 번에 받을 문장 수


def build_pattern_prompt(pat: tuple, need: int, words: list[str]) -> str:
    pid, label, ko, lv, _, ex = pat
    note = PATTERN_NOTES.get(pid, "")
    return f"""일본어 청해 연습 앱에 쓸 예문을 만들어줘.

문형: {label} — {ko} (JLPT {lv}, 예: {ex})
{note}
레벨 규칙: {LEVELS['N3']['rule']}

이 문형이 들어간 예문을 {need}개 만들어줘.
- 문형이 붙은 덩어리(동사·형용사 + 문형, 예: 「{ex}」)가 문장 중간이나 끝에 자연스럽게 들어가게.
- 매번 다른 동사·형용사를 써줘. 가능하면 이 단어들 중에서 골라: {"、".join(words)}
- 상황과 화제는 일상, 학교, 회사, 가게, 여행 등으로 다양하게. 반말과 존댓말을 섞어서.

출력은 JSON 배열만. 설명이나 코드 블록 없이. 각 원소는:
{{"text": "일본어 문장", "reading": "문장 전체의 읽기 (한자는 히라가나로, 외래어는 가타카나 그대로, 문장부호는 유지)", "ko": "자연스러운 한국어 번역", "target": "문장 속 문형 덩어리를 글자 그대로 (예: {ex})", "target_reading": "그 덩어리의 읽기"}}"""


def validate_pattern(item: dict, pat: tuple) -> tuple[dict | None, str]:
    pid, marker = pat[0], pat[4]
    text, reading, ko, target, tr = (str(item.get(k, "")).strip() for k in ("text", "reading", "ko", "target", "target_reading"))
    if not (text and reading and ko and target and tr):
        return None, "빈 항목"
    if text.count(target) != 1 and target.endswith("だ") and text.count(target[:-1]) == 1:
        # 문장에서는 ～ところです·～はずなのに처럼 쓰였는데 덩어리를 ～だ로 적어 보낸 경우 → だ를 떼고 맞춘다
        target, tr = target[:-1], tr[:-1] if tr.endswith("だ") else tr
    if text.count(target) != 1:
        return None, "목표 덩어리 없음 또는 중복"
    if not re.search(marker, target):
        return None, "문형이 덩어리에 없음"
    length = len(PUNCT.sub("", text))
    if not LEVELS["N3"]["min"] <= length <= LEVELS["N3"]["max"] + 5:
        return None, f"길이 {length}자"
    if not (KANA.match(reading) and KANA.match(tr)):
        return None, "읽기에 가나 아닌 글자"
    if tr not in reading:
        return None, "읽기에 덩어리 읽기 없음"
    start = text.find(target)
    return {"verb_id": pid, "form": "pattern", "level": "N3", "text": text, "reading": reading,
            "ko": ko, "target": [start, start + len(target)], "target_reading": tr}, ""


BATCH_API = "https://api.anthropic.com/v1/messages/batches"


def _api(url: str, key: str, body: dict | None = None) -> bytes:
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json",
    })
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=120) as res:
                return res.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 529):
                time.sleep(min(2 ** attempt * 5, 120))
                continue
            raise RuntimeError(f"API 오류 {e.code}: {e.read().decode()[:300]}") from e
        except (urllib.error.URLError, TimeoutError):
            time.sleep(min(2 ** attempt * 5, 120))
    raise RuntimeError("Batch API 재시도 횟수 초과")


def run_batch(prompts: list[str], key: str, model: str, poll: int = 60) -> list[list[dict] | None]:
    """프롬프트들을 Batch로 보내고, 끝날 때까지 기다렸다가 순서대로 결과를 돌려준다 (실패는 None)."""
    batch = json.loads(_api(BATCH_API, key, {"requests": [
        {"custom_id": f"t{i}", "params": {
            "model": model, "max_tokens": 16000, "thinking": {"type": thinking_for(model)},
            "messages": [{"role": "user", "content": p}]}}
        for i, p in enumerate(prompts)]}))
    print(f"Batch 제출: {batch['id']} · 요청 {len(prompts)}개", flush=True)
    while batch["processing_status"] != "ended":
        time.sleep(poll)
        batch = json.loads(_api(f"{BATCH_API}/{batch['id']}", key))
        c = batch.get("request_counts", {})
        print(f"  진행 중… 완료 {c.get('succeeded', 0)} · 실패 {c.get('errored', 0)} · 남음 {c.get('processing', 0)}", flush=True)

    results: list[list[dict] | None] = [None] * len(prompts)
    errors: dict[str, int] = {}
    for line in _api(batch["results_url"], key).decode().splitlines():
        r = json.loads(line)
        i = int(r["custom_id"][1:])
        res = r["result"]
        if res["type"] != "succeeded":
            msg = json.dumps(res.get("error", res["type"]), ensure_ascii=False)[:200]
            errors[msg] = errors.get(msg, 0) + 1
            continue
        text = "".join(b.get("text", "") for b in res["message"]["content"] if b.get("type") == "text")
        try:
            results[i] = parse_items(text)
        except json.JSONDecodeError:
            errors["JSON 형식 깨짐"] = errors.get("JSON 형식 깨짐", 0) + 1
    for msg, c in errors.items():
        print(f"  실패 {c}개: {msg}")
    return results


def main() -> None:
    key = os.environ.get("ANTHROPIC_API_KEY")
    model = os.environ.get("LLM_MODEL") or DEFAULT_MODEL
    limit = int(os.environ.get("SENT_LIMIT") or 0)
    n = int(os.environ.get("SENT_PER_FORM") or 3)

    verbs = json.loads(CONJ.read_text(encoding="utf-8"))[: limit or None]
    sentences, rejected = load(OUT), load(REJECTED)

    # 📝 신고된 문장 빼기 (같은 문장이 다시 만들어지지 않도록 seen에는 남긴다)
    bad = set(re.findall(r"s\d{5}", BAD.read_text(encoding="utf-8"))) if BAD.exists() else set()
    removed = [s for s in sentences if s["id"] in bad]
    if removed:
        sentences = [s for s in sentences if s["id"] not in bad]
        rejected += [{**s, "reason": "신고: 문장 어색함"} for s in removed]
        print(f"신고된 문장 {len(removed)}개를 빼고 새로 채움")
    removed_texts = {s["text"] for s in removed}
    next_num = [max([int(x["id"][1:]) for x in sentences + removed if x.get("id", "").startswith("s")] or [0]) + 1]

    def new_id() -> str:
        """문장을 빼도 ID가 겹치지 않게, 지금까지 쓴 가장 큰 번호 다음 번호를 준다."""
        i = next_num[0]
        next_num[0] += 1
        return f"s{i:05d}"
    have: dict[tuple, int] = {}
    for s in sentences:
        if s.get("model", "claude-haiku-5-5") != model:
            continue  # 다른 모델이 만든 문장은 세지 않는다
        k = (s["verb_id"], s["form"], s["level"])
        have[k] = have.get(k, 0) + 1

    tasks = []
    for v in verbs:
        for lv in levels_for(v):
            todo = [(k, f, n - have.get((v["id"], k, lv), 0)) for k, f in forms_for(v, lv)
                    if have.get((v["id"], k, lv), 0) < n]  # 모자란 만큼만 요청
            for i in range(0, len(todo), CHUNK):
                tasks.append((v, lv, todo[i:i + CHUNK]))
    # 문형 작업: 문형마다 모자란 만큼, 15문장씩 나눠서
    word_pool = [v["verb"] for v in json.loads(CONJ.read_text(encoding="utf-8"))]
    have_p: dict[str, int] = {}
    for s in sentences:
        if s.get("form") == "pattern" and s.get("model") == model:
            have_p[s["verb_id"]] = have_p.get(s["verb_id"], 0) + 1
    ptasks = []
    for pat in (PATTERNS if not limit else []):
        missing = PATTERN_PER - have_p.get(pat[0], 0)
        for i in range(0, max(missing, 0), PATTERN_CHUNK):
            words = random.Random(f"{pat[0]}-{have_p.get(pat[0], 0)}-{i}").sample(word_pool, 25)
            ptasks.append((pat, min(PATTERN_CHUNK, missing - i), words))
    print(f"문형 호출 {len(ptasks)}번 예정")

    use_batch = (os.environ.get("SENT_BATCH") or "1") == "1"
    print(f"LLM 호출 {len(tasks)}번 예정 · 모델 {model} · 형태당 {n}문장 · {'Batch' if use_batch else '실시간'}")
    if not key:
        print("ANTHROPIC_API_KEY가 없어 여기서 멈춤 (dry run)")
        return
    if removed:  # 새로 만들 게 없더라도 뺀 결과는 저장
        OUT.write_text(json.dumps(sentences, ensure_ascii=False, indent=1), encoding="utf-8")
        REJECTED.write_text(json.dumps(rejected, ensure_ascii=False, indent=1), encoding="utf-8")

    lock = threading.Lock()
    stats = {"passed": 0, "failed": 0, "done": 0, "stop": False}
    reasons: dict[str, int] = {}
    seen = {s["text"] for s in sentences} | removed_texts

    def ingest(task: tuple, items: list[dict]) -> None:
        v, lv, todo = task
        allowed = {k: f for k, f, _ in todo}
        with lock:  # 결과 반영과 저장은 한 번에 하나씩
            for item in items:
                ok, why = validate(item, v, lv, allowed)
                k = (v["id"], ok["form"], lv) if ok else None
                if ok and ok["text"] not in seen and have.get(k, 0) < n:
                    ok["id"] = new_id()
                    ok["model"] = model
                    sentences.append(ok)
                    seen.add(ok["text"])
                    have[k] = have.get(k, 0) + 1
                    stats["passed"] += 1
                else:
                    why = why or "중복 또는 초과"
                    rejected.append({"verb": v["verb"], "level": lv, "reason": why, "model": model, **item})
                    reasons[why] = reasons.get(why, 0) + 1
                    stats["failed"] += 1
            stats["done"] += 1
            print(f"  [{stats['done']}/{len(tasks)}] {v['verb']} {lv}: "
                  f"통과 누적 {stats['passed']}, 탈락 누적 {stats['failed']}")
            # 중간 저장: 도중에 끊겨도 여기까지는 남는다
            OUT.write_text(json.dumps(sentences, ensure_ascii=False, indent=1), encoding="utf-8")
            REJECTED.write_text(json.dumps(rejected, ensure_ascii=False, indent=1), encoding="utf-8")

    def run(task: tuple) -> None:
        v, lv, todo = task
        if stats["stop"]:
            return
        try:
            items = call_llm(build_prompt(v, lv, todo), key, model)
        except RuntimeError as e:
            with lock:
                stats["done"] += 1
                print(f"  [{stats['done']}/{len(tasks)}] {v['verb']} {lv} 실패: {e}")
                if "API 오류" in str(e):
                    stats["stop"] = True  # 키 오류 등은 계속해도 소용없음
            return
        ingest(task, items)

    def ingest_pattern(ptask: tuple, items: list[dict]) -> None:
        pat, need, _ = ptask
        got = 0
        for item in items:
            ok, why = validate_pattern(item, pat)
            if ok and ok["text"] not in seen and got < need:
                ok["id"] = new_id()
                ok["model"] = model
                sentences.append(ok)
                seen.add(ok["text"])
                got += 1
                stats["passed"] += 1
            else:
                why = why or "중복 또는 초과"
                rejected.append({"verb": pat[1], "level": "N3", "reason": why, "model": model, **item})
                reasons[why] = reasons.get(why, 0) + 1
                stats["failed"] += 1
        print(f"  문형 {pat[1]}: 통과 {got}/{need}")
        OUT.write_text(json.dumps(sentences, ensure_ascii=False, indent=1), encoding="utf-8")
        REJECTED.write_text(json.dumps(rejected, ensure_ascii=False, indent=1), encoding="utf-8")

    pprompts = [build_pattern_prompt(pat, need, words) for pat, need, words in ptasks]
    if use_batch and (tasks or ptasks):
        results = run_batch([build_prompt(v, lv, todo) for v, lv, todo in tasks] + pprompts, key, model)
        for task, items in zip(tasks, results[:len(tasks)]):
            if items is not None:
                ingest(task, items)
        for ptask, items in zip(ptasks, results[len(tasks):]):
            if items is not None:
                ingest_pattern(ptask, items)
    else:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            list(pool.map(run, tasks))
        for ptask, prompt in zip(ptasks, pprompts):
            try:
                ingest_pattern(ptask, call_llm(prompt, key, model))
            except RuntimeError as e:
                print(f"  문형 {ptask[0][1]} 실패: {e}")
    passed, failed = stats["passed"], stats["failed"]

    total = passed + failed
    print(f"\n통과 {passed} / 탈락 {failed}" + (f" (통과율 {passed / total:.0%})" if total else ""))
    for why, c in sorted(reasons.items(), key=lambda x: -x[1]):
        print(f"  탈락 이유 · {why}: {c}")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        sys.exit(str(e))
