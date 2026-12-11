"""활용 엔진 테스트. 실행: pytest -q"""
import re

import pytest

from conjugator import FORMS, build_all, conjugate
from verbs import MEANINGS, VERBS

LOOKUP = {v[0]: v for v in VERBS}


def form(verb: str, key: str, field: str = "surface") -> str:
    surface, reading, group, _ = LOOKUP[verb]
    return conjugate(surface, reading, group)[key][field]


@pytest.mark.parametrize("verb,key,expected", [
    # 기본
    ("食べる", "negative", "食べない"),
    ("食べる", "causative_passive", "食べさせられる"),
    ("見る", "imperative", "見ろ"),
    ("見る", "potential", "見られる"),
    # 함정 ①: る로 끝나지만 5단동사
    ("帰る", "negative", "帰らない"),
    ("入る", "te", "入って"),
    ("知る", "past", "知った"),
    # 함정 ②: 行く의 て형 예외 (聞く는 규칙대로)
    ("行く", "te", "行って"),
    ("行く", "tara", "行ったら"),
    ("行く", "chau", "行っちゃう"),
    ("行く", "toku", "行っとく"),
    ("聞く", "te", "聞いて"),
    # 함정 ③: ある의 부정형
    ("ある", "negative", "ない"),
    ("ある", "past_negative", "なかった"),
    ("ある", "nakya", "なきゃ"),
    # 탁음 て형 → じゃう / どく
    ("読む", "chau", "読んじゃう"),
    ("読む", "toku", "読んどく"),
    ("読む", "progressive", "読んでる"),
    ("泳ぐ", "te", "泳いで"),
    ("泳ぐ", "chau", "泳いじゃう"),
    # う동사 → わ
    ("買う", "negative", "買わない"),
    ("買う", "passive", "買われる"),
    # 사역수동: 축약형 vs す동사
    ("書く", "causative_passive", "書かされる"),
    ("話す", "causative_passive", "話させられる"),
    # 기타 5단
    ("待つ", "ba", "待てば"),
    ("待つ", "volitional", "待とう"),
    ("待つ", "imperative", "待て"),
    # する / する동사
    ("する", "potential", "できる"),
    ("心配する", "masu", "心配します"),
    ("心配する", "causative_passive", "心配させられる"),
])
def test_surface(verb, key, expected):
    assert form(verb, key) == expected


@pytest.mark.parametrize("key,surface,reading", [
    ("dictionary", "来る", "くる"),
    ("masu", "来ます", "きます"),
    ("negative", "来ない", "こない"),
    ("imperative", "来い", "こい"),
    ("ba", "来れば", "くれば"),
    ("causative_passive", "来させられる", "こさせられる"),
])
def test_kuru(key, surface, reading):
    assert form("来る", key) == surface
    assert form("来る", key, "reading") == reading


def test_reading_follows_surface():
    assert form("行く", "toku", "reading") == "いっとく"
    assert form("食べる", "chau", "reading") == "たべちゃう"


def test_verb_counts():
    levels = [v[3] for v in VERBS]
    assert len(VERBS) == 100
    assert levels.count("N5") == 50 and levels.count("N3") == 50
    assert len({v[0] for v in VERBS}) == 100  # 중복 없음


def test_all_forms_generated():
    data = build_all()
    hira = re.compile(r"^[ぁ-ゟ]+$")
    for v in data:
        assert len(v["forms"]) == len(FORMS) == 21
        for key, f in v["forms"].items():
            assert f["surface"], (v["verb"], key)
            assert hira.match(f["reading"]), (v["verb"], key, f["reading"])


def test_every_verb_has_meaning():
    assert {v[0] for v in VERBS} == set(MEANINGS)


# ---------- 문장 검증 (sentences.py) ----------
import sentences as S

_V = {"id": "v001", "verb": "行く", "level": "N5", "forms": {}}


def _allowed(key="toku"):
    surface, reading, group, _ = LOOKUP["行く"]
    return {key: conjugate(surface, reading, group)[key]}


def test_validate_pass():
    ok, why = S.validate({"form": "toku", "text": "明日の会議の前に、駅まで行っとくね。",
                          "reading": "あしたのかいぎのまえに、えきまでいっとくね。", "ko": "역까지 가 둘게."},
                         _V, "N3", _allowed())
    assert why == "" and ok["text"][ok["target"][0]:ok["target"][1]] == "行っとく"


@pytest.mark.parametrize("text,reading,reason", [
    ("駅まで行っておくね。", "えきまでいっておくね。", "목표 형태 없음"),
    ("駅まで行っとく。帰りも駅に行っとくよ。", "えきまでいっとく。かえりもえきにいっとくよ。", "중복"),
    ("行っとく。", "いっとく。", "길이"),
    ("明日の会議の前に、駅まで行っとくね。", "明日のかいぎのまえに、えきまでいっとくね。", "가나 아닌"),
])
def test_validate_reject(text, reading, reason):
    ok, why = S.validate({"form": "toku", "text": text, "reading": reading, "ko": "x"},
                         _V, "N3", _allowed())
    assert ok is None and reason in why


def test_levels_and_forms():
    data = {v["verb"]: v for v in build_all()}
    assert S.levels_for(data["行く"]) == ["N5", "N3"]
    assert S.levels_for(data["思う"]) == ["N3"]
    assert all(f["level"] == "N5" for _, f in S.forms_for(data["行く"], "N5"))


def test_validate_flex_and_digits():
    ok, why = S.validate({"form": "causative_passive", "text": "母に頼まれて、いやいや買い物に行かされたんだ。",
                          "reading": "ははにたのまれて、いやいやかいものにいかされたんだ。", "ko": "x"},
                         _V, "N3", _allowed("causative_passive"))
    assert why == "" and ok["text"][ok["target"][0]:ok["target"][1]] == "行かされた"
    ok, why = S.validate({"form": "dictionary", "text": "毎日、6時に家に行く。", "reading": "まいにち、6じにいえにいく。", "ko": "x"},
                         _V, "N5", _allowed("dictionary"))
    assert why == ""


def test_thinking_fallback(monkeypatch):
    import io, json, urllib.error
    calls = []

    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass

    def fake(req, timeout=0):
        body = json.loads(req.data)
        calls.append(body["thinking"]["type"])
        if body["thinking"]["type"] == "disabled":
            raise urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b'{"message":"send between_tools"}'))
        return R(json.dumps({"content": [{"type": "text", "text": "[]"}]}).encode())

    monkeypatch.setattr(S.urllib.request, "urlopen", fake)
    S.THINKING_OFF.clear()
    assert S.call_llm("p", "k", "sonnet") == []
    assert calls == ["disabled", "between_tools"]


def test_katakana_reading_allowed():
    ok, why = S.validate({"form": "masu", "text": "午後、デパートへ行きます。", "reading": "ごご、デパートへいきます。", "ko": "x"},
                         _V, "N5", _allowed("masu"))
    assert why == ""


def test_main_concurrent(monkeypatch, tmp_path):
    """가짜 LLM으로 전체 흐름(동시 실행, 저장, 중복 제거)을 돌려본다."""
    import json
    monkeypatch.setattr(S, "OUT", tmp_path / "s.json")
    monkeypatch.setattr(S, "REJECTED", tmp_path / "r.json")
    data = {v["id"]: v for v in build_all()}

    def fake_llm(prompt, key, model):
        out = []
        for line in prompt.splitlines():
            if line.startswith("- ") and ": 「" in line:
                k = line[2:line.index(":")]
                surf = line[line.index("「") + 1:line.index("」")]
                need = int(line.rsplit("× ", 1)[1].rstrip("개"))
                for i in range(need):
                    out.append({"form": k, "text": f"きのう{'あ' * (i + 8)}、{surf}。",
                                "reading": "x", "ko": "x"})
        return out

    monkeypatch.setattr(S, "call_llm", fake_llm)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("SENT_LIMIT", "1")
    S.main()
    rej = json.loads((tmp_path / "r.json").read_text())
    ok = json.loads((tmp_path / "s.json").read_text())
    # reading이 "x"라 전부 탈락해야 하고, 여러 스레드가 같이 써도 빠짐없이 기록돼야 한다
    n_forms = len(S.forms_for(data["v001"], "N5")) + len(S.forms_for(data["v001"], "N3"))
    assert ok == [] and len(rej) == n_forms * 3


def test_thinking_fallback_concurrent(monkeypatch):
    """다른 요청이 먼저 between_tools를 알아낸 뒤에 거절당한 요청도 다시 보내야 한다."""
    import io, json, urllib.error

    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass

    def fake(req, timeout=0):
        body = json.loads(req.data)
        if body["thinking"]["type"] == "disabled":
            S.THINKING_OFF["sonnet"] = "between_tools"  # 그 사이 다른 스레드가 먼저 기록
            raise urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b'{"message":"send between_tools"}'))
        return R(json.dumps({"content": [{"type": "text", "text": "[]"}]}).encode())

    monkeypatch.setattr(S.urllib.request, "urlopen", fake)
    S.THINKING_OFF.clear()
    assert S.call_llm("p", "k", "sonnet") == []


def test_prompt_asks_only_missing():
    v = {x["id"]: x for x in build_all()}["v001"]
    k, f = S.forms_for(v, "N5")[0]
    assert "× 2개" in S.build_prompt(v, "N5", [(k, f, 2)])
