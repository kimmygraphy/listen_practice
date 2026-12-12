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
        assert len(v["forms"]) == (21 if v["pos"] == "verb" else 10)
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
    monkeypatch.setenv("SENT_BATCH", "0")  # 실시간 모드 흐름 검사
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



# ---------- 형용사 ----------
from adjectives import ADJ_MEANINGS, ADJECTIVES
from conjugator import conjugate_adj


@pytest.mark.parametrize("word,kind,key,expected", [
    ("高い", "i", "past", "高かった"),
    ("高い", "i", "negative", "高くない"),
    ("高い", "i", "ba", "高ければ"),
    ("高い", "i", "sou", "高そう"),
    ("いい", "i", "past", "よかった"),       # 함정: いい → よ
    ("いい", "i", "negative", "よくない"),
    ("いい", "i", "sou", "よさそう"),
    ("いい", "i", "dictionary", "いい"),
    ("少ない", "i", "sou", "少なそう"),      # さ 안 들어감
    ("きれい", "na", "negative", "きれいじゃない"),  # 함정: い로 끝나도 な형용사
    ("嫌い", "na", "past", "嫌いだった"),
    ("静か", "na", "adverb", "静かに"),
    ("静か", "na", "ba", "静かなら"),
])
def test_adjective(word, kind, key, expected):
    assert conjugate_adj(word, kind)[key] == expected


def test_adjective_counts_and_ids():
    data = build_all()
    adj = [v for v in data if v["pos"] == "adj"]
    assert len(ADJECTIVES) == 60 and len(adj) == 60
    assert [a["level"] for a in adj].count("N5") == 30
    assert {a[0] for a in ADJECTIVES} == set(ADJ_MEANINGS)
    assert adj[0]["id"] == "a001" and len({v["id"] for v in data}) == 160


def test_adjective_prompt_and_sugiru_flex():
    data = {v["verb"]: v for v in build_all()}
    v = data["高い"]
    k, f = "sugiru", v["forms"]["sugiru"]
    prompt = S.build_prompt(v, "N3", [(k, f, 2)])
    assert "い형용사: 高い" in prompt and "동사:" not in prompt
    ok, why = S.validate({"form": "sugiru", "text": "このかばんは値段が高すぎたので、結局買わなかった。",
                          "reading": "このかばんはねだんがたかすぎたので、けっきょくかわなかった。", "ko": "x"},
                         v, "N3", {k: f})
    assert why == "" and ok["text"][ok["target"][0]:ok["target"][1]] == "高すぎた"


def test_batch_flow(monkeypatch):
    """Batch 제출 → 진행 확인 → 결과 받기를 가짜 서버로 돌려본다."""
    import io, json
    calls = []

    def fake_api(url, key, body=None):
        calls.append(url)
        if body:  # 제출
            assert body["requests"][0]["params"]["thinking"]["type"] == "between_tools"
            return json.dumps({"id": "b1", "processing_status": "in_progress"}).encode()
        if url.endswith("/b1"):
            return json.dumps({"id": "b1", "processing_status": "ended", "results_url": "R",
                               "request_counts": {"succeeded": 1, "errored": 1}}).encode()
        lines = [
            {"custom_id": "t0", "result": {"type": "succeeded", "message": {"content": [
                {"type": "text", "text": '[{"form":"te","text":"a","reading":"a","ko":"a"}]'}]}}},
            {"custom_id": "t1", "result": {"type": "errored", "error": {"type": "overloaded"}}},
        ]
        return "\n".join(json.dumps(x) for x in lines).encode()

    monkeypatch.setattr(S, "_api", fake_api)
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    res = S.run_batch(["p0", "p1"], "k", "claude-sonnet-5-5")
    assert res[0][0]["form"] == "te" and res[1] is None and len(calls) == 3


# ---------- 문형 ----------
from patterns import PATTERNS


def test_patterns_basic():
    assert len(PATTERNS) == 18 and len({p[0] for p in PATTERNS}) == 18
    assert [p[3] for p in PATTERNS].count("N4") == 9


def test_validate_pattern():
    pat = next(p for p in PATTERNS if p[0] == "p01")  # ～てみる
    good = {"text": "駅前に新しいラーメン屋ができたから、今度食べてみたいな。",
            "reading": "えきまえにあたらしいラーメンやができたから、こんどたべてみたいな。",
            "ko": "x", "target": "食べてみたい", "target_reading": "たべてみたい"}
    ok, why = S.validate_pattern(good, pat)
    assert why == "" and ok["text"][ok["target"][0]:ok["target"][1]] == "食べてみたい" and ok["form"] == "pattern"
    bad = dict(good, target="食べたい", target_reading="たべたい", text=good["text"].replace("食べてみたい", "食べたい"),
               reading=good["reading"].replace("たべてみたい", "たべたい"))
    assert S.validate_pattern(bad, pat)[1] == "문형이 덩어리에 없음"


def test_pattern_prompt():
    pat = next(p for p in PATTERNS if p[0] == "p11")
    prompt = S.build_pattern_prompt(pat, 15, ["食べる", "高い"])
    assert "～そうだ (전문)" in prompt and "伝聞" in prompt and "15개" in prompt


def test_validate_pattern_trailing_da():
    pat = next(p for p in PATTERNS if p[0] == "p15")  # ～ところだ
    item = {"text": "やっと荷物が届いたところなので、まだ中を見ていません。",
            "reading": "やっとにもつがとどいたところなので、まだなかをみていません。",
            "ko": "x", "target": "届いたところだ", "target_reading": "とどいたところだ"}
    ok, why = S.validate_pattern(item, pat)
    assert why == "" and ok["text"][ok["target"][0]:ok["target"][1]] == "届いたところ" and ok["target_reading"] == "とどいたところ"


def test_bad_sentences_removed_and_ids_unique(monkeypatch, tmp_path):
    import json
    out, rej, bad = tmp_path / "s.json", tmp_path / "r.json", tmp_path / "bad.txt"
    base = {"verb_id": "v001", "form": "te", "level": "N5", "reading": "x", "ko": "x", "target": [0, 1],
            "model": "claude-sonnet-5-5"}
    out.write_text(json.dumps([{**base, "id": "s00001", "text": "A"}, {**base, "id": "s00002", "text": "B"}]))
    bad.write_text("# 신고\ns00001")
    monkeypatch.setattr(S, "OUT", out); monkeypatch.setattr(S, "REJECTED", rej); monkeypatch.setattr(S, "BAD", bad)
    monkeypatch.setattr(S, "PATTERNS", [])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k"); monkeypatch.setenv("SENT_LIMIT", "1"); monkeypatch.setenv("SENT_BATCH", "0")
    made = []

    def fake_llm(prompt, key, model):
        items = []
        for line in prompt.splitlines():
            if line.startswith("- te: 「"):
                items.append({"form": "te", "text": "駅まで行って、それから学校に行きました。",
                              "reading": "えきまでいって、それからがっこうにいきました。", "ko": "x"})
        made.append(prompt)
        return items

    monkeypatch.setattr(S, "call_llm", fake_llm)
    S.main()
    kept = json.loads(out.read_text())
    ids = [x["id"] for x in kept]
    assert "s00001" not in ids and len(ids) == len(set(ids)) and all(i != "s00002" for i in ids[1:])
    assert any(r.get("reason") == "신고: 문장 어색함" for r in json.loads(rej.read_text()))
