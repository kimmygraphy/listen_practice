"""웹 화면용 문장 데이터 만들기.

data/sentences.json에서 채택한 모델(Sonnet)의 문장만 골라, 필요한 항목만 담은
가벼운 파일 web/data/sentences.json으로 내보낸다.

한 문장 = [문장ID, 단어ID, 형태, 레벨, 문장, 읽기, 한국어, 목표 시작, 목표 끝, (문형만) 목표 읽기]
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "sentences.json"
OUT = ROOT / "web" / "data" / "sentences.json"
MODEL = "claude-sonnet-5-5"


def main() -> None:
    rows = [
        [s["id"], s["verb_id"], s["form"], s["level"], s["text"], s["reading"], s["ko"], *s["target"],
         *([s["target_reading"]] if "target_reading" in s else [])]
        for s in json.loads(SRC.read_text(encoding="utf-8"))
        if s.get("model") == MODEL
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"문장 {len(rows)}개 → {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1024:.0f}KB)")


if __name__ == "__main__":
    main()
