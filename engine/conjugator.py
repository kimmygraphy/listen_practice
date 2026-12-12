"""일본어 동사 활용 엔진 (MVP: 21개 형태).

- 표기(食べた)와 읽기(たべた)를 함께 만든다. 읽기는 TTS 입력용.
- 실행하면 동사 100개 × 21형태를 data/conjugations.json으로 내보낸다.
"""
from __future__ import annotations

import json
from pathlib import Path

from adjectives import ADJ_MEANINGS, ADJ_UNNATURAL, ADJECTIVES
from verbs import MEANINGS, UNNATURAL, VERBS

# 5단동사 어미별 행: あ·い·う·え·お단
ROWS = {
    "う": "わいうえお", "く": "かきくけこ", "ぐ": "がぎぐげご",
    "す": "さしすせそ", "つ": "たちつてと", "ぬ": "なにぬねの",
    "ぶ": "ばびぶべぼ", "む": "まみむめも", "る": "らりるれろ",
}
A, I, U, E, O = range(5)

# (키, 한국어 이름, 레벨)
FORMS = [
    ("dictionary", "사전형", "N5"),
    ("masu", "ます형", "N5"),
    ("past", "과거", "N5"),
    ("te", "て형", "N5"),
    ("negative", "부정", "N5"),
    ("past_negative", "과거부정", "N5"),
    ("progressive", "진행(구어)", "N5"),
    ("tai", "희망", "N5"),
    ("mashou", "권유", "N5"),
    ("potential", "가능", "N3"),
    ("passive", "수동", "N3"),
    ("causative", "사역", "N3"),
    ("causative_passive", "사역수동", "N3"),
    ("tara", "조건 たら", "N3"),
    ("ba", "조건 ば", "N3"),
    ("volitional", "의지", "N3"),
    ("imperative", "명령", "N3"),
    ("prohibitive", "금지", "N3"),
    ("chau", "축약 ちゃう", "N3"),
    ("toku", "축약 とく", "N3"),
    ("nakya", "축약 なきゃ", "N3"),
]


# 형용사 활용형 (키, 한국어 이름, 레벨)
ADJ_FORMS = [
    ("dictionary", "사전형", "N5"),
    ("polite", "정중형", "N5"),
    ("past", "과거", "N5"),
    ("negative", "부정", "N5"),
    ("past_negative", "과거부정", "N5"),
    ("te", "て형", "N5"),
    ("adverb", "부사형", "N5"),
    ("ba", "조건", "N3"),
    ("sou", "추측 そう", "N3"),
    ("sugiru", "과도 すぎる", "N3"),
]


def conjugate_adj(word: str, kind: str) -> dict[str, str]:
    """형용사 활용. 표기와 읽기에 각각 적용한다 (끝부분만 바뀌므로)."""
    if kind == "i":
        base = word[:-1]
        # いい는 활용할 때 よ로 바뀐다: よかった, よくない, よさそう …
        st = base[:-1] + "よ" if word.endswith("いい") and len(word) == 2 else base
        return {
            "dictionary": word, "polite": word + "です",
            "past": st + "かった", "negative": st + "くない", "past_negative": st + "くなかった",
            "te": st + "くて", "adverb": st + "く", "ba": st + "ければ",
            "sou": st + ("さそう" if word == "いい" else "そう"), "sugiru": st + "すぎる",
        }
    if kind == "na":
        return {
            "dictionary": word + "だ", "polite": word + "です",
            "past": word + "だった", "negative": word + "じゃない", "past_negative": word + "じゃなかった",
            "te": word + "で", "adverb": word + "に", "ba": word + "なら",
            "sou": word + "そう", "sugiru": word + "すぎる",
        }
    raise ValueError(f"알 수 없는 형용사 종류: {kind}")


def _row(word: str, col: int) -> str:
    """5단동사 어미를 다른 단으로 바꾼다. 例) 書く + A → 書か"""
    return word[:-1] + ROWS[word[-1]][col]


def _godan_te(word: str, is_iku: bool) -> str:
    stem, end = word[:-1], word[-1]
    if is_iku:  # 行く만 예외: 行いて(✕) → 行って
        return stem + "って"
    return stem + {
        "う": "って", "つ": "って", "る": "って",
        "む": "んで", "ぶ": "んで", "ぬ": "んで",
        "く": "いて", "ぐ": "いで", "す": "して",
    }[end]


def _bases(word: str, group: str, reading: str) -> dict[str, str]:
    """활용의 재료가 되는 기본형들을 만든다."""
    if group == "godan":
        te = _godan_te(word, is_iku=(reading == "いく"))
        nai = "ない" if reading == "ある" else _row(word, A) + "ない"
        return {
            "dict": word, "i": _row(word, I), "nai": nai, "te": te,
            "potential": _row(word, E) + "る",
            "passive": _row(word, A) + "れる",
            "causative": _row(word, A) + "せる",
            # す로 끝나면 축약형(話さされる)이 없음 → 話させられる
            "causative_passive": _row(word, A) + ("せられる" if word.endswith("す") else "される"),
            "ba": _row(word, E) + "ば",
            "volitional": _row(word, O) + "う",
            "imperative": _row(word, E),
        }
    if group == "ichidan":
        s = word[:-1]
        return {
            "dict": word, "i": s, "nai": s + "ない", "te": s + "て",
            "potential": s + "られる", "passive": s + "られる",
            "causative": s + "させる", "causative_passive": s + "させられる",
            "ba": s + "れば", "volitional": s + "よう", "imperative": s + "ろ",
        }
    if group == "suru":
        p = word[:-2]  # 心配する → 心配
        return {
            "dict": word, "i": p + "し", "nai": p + "しない", "te": p + "して",
            "potential": p + "できる", "passive": p + "される",
            "causative": p + "させる", "causative_passive": p + "させられる",
            "ba": p + "すれば", "volitional": p + "しよう", "imperative": p + "しろ",
        }
    if group == "kuru":  # 읽기로 만들고, 표기는 첫 글자만 来로 바꾼다
        return {
            "dict": "くる", "i": "き", "nai": "こない", "te": "きて",
            "potential": "こられる", "passive": "こられる",
            "causative": "こさせる", "causative_passive": "こさせられる",
            "ba": "くれば", "volitional": "こよう", "imperative": "こい",
        }
    raise ValueError(f"알 수 없는 그룹: {group}")


def _forms_from_bases(b: dict[str, str]) -> dict[str, str]:
    te, nai = b["te"], b["nai"]
    ta = te[:-1] + ("た" if te.endswith("て") else "だ")
    voiced = te.endswith("で")  # 読んで → 読んじゃう / 読んどく
    return {
        "dictionary": b["dict"],
        "masu": b["i"] + "ます",
        "past": ta,
        "te": te,
        "negative": nai,
        "past_negative": nai[:-1] + "かった",
        "progressive": te + "る",
        "tai": b["i"] + "たい",
        "mashou": b["i"] + "ましょう",
        "potential": b["potential"],
        "passive": b["passive"],
        "causative": b["causative"],
        "causative_passive": b["causative_passive"],
        "tara": ta + "ら",
        "ba": b["ba"],
        "volitional": b["volitional"],
        "imperative": b["imperative"],
        "prohibitive": b["dict"] + "な",
        "chau": te[:-1] + ("じゃう" if voiced else "ちゃう"),
        "toku": te[:-1] + ("どく" if voiced else "とく"),
        "nakya": nai[:-1] + "きゃ",
    }


def conjugate(surface: str, reading: str, group: str) -> dict[str, dict[str, str]]:
    """{형태 키: {"surface": 표기, "reading": 읽기}}를 돌려준다."""
    if group == "kuru":
        r = _forms_from_bases(_bases("くる", "kuru", "くる"))
        return {k: {"surface": "来" + v[1:], "reading": v} for k, v in r.items()}

    s = _forms_from_bases(_bases(surface, group, reading))
    r = _forms_from_bases(_bases(reading, group, reading))
    return {k: {"surface": s[k], "reading": r[k]} for k in s}


def build_all() -> list[dict]:
    """동사(v001~)와 형용사(a001~)를 한 목록으로. 이후 파이프라인은 둘을 같은 방식으로 다룬다."""
    out = []
    for i, (surface, reading, group, level) in enumerate(VERBS, start=1):
        conj = conjugate(surface, reading, group)
        skip = UNNATURAL.get(surface, set())
        out.append({
            "id": f"v{i:03d}",  # 음성 파일 이름 등에 쓰는 고정 ID
            "pos": "verb",
            "verb": surface,
            "reading": reading,
            "meaning": MEANINGS[surface],
            "group": group,
            "level": level,
            "forms": {
                key: {**conj[key], "label": label, "level": form_level,
                      "natural": key not in skip}
                for key, label, form_level in FORMS
            },
        })
    for i, (surface, reading, kind, level) in enumerate(ADJECTIVES, start=1):
        s_forms, r_forms = conjugate_adj(surface, kind), conjugate_adj(reading, kind)
        skip = ADJ_UNNATURAL.get(surface, set())
        out.append({
            "id": f"a{i:03d}",
            "pos": "adj",
            "kind": kind,
            "verb": surface,  # 화면·파이프라인이 공통으로 쓰는 표제어 필드
            "reading": reading,
            "meaning": ADJ_MEANINGS[surface],
            "group": f"{kind}-adj",
            "level": level,
            "forms": {
                key: {"surface": s_forms[key], "reading": r_forms[key], "label": label,
                      "level": form_level, "natural": key not in skip}
                for key, label, form_level in ADJ_FORMS
            },
        })
    return out


if __name__ == "__main__":
    data = build_all()
    path = Path(__file__).resolve().parent.parent / "data" / "conjugations.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    total = sum(len(v["forms"]) for v in data)
    n_adj = sum(1 for v in data if v["pos"] == "adj")
    print(f"동사 {len(data) - n_adj}개 + 형용사 {n_adj}개, 활용형 {total}개 → data/{path.name}")
