from pathlib import Path
from plpl.parser import parse, ParseError
from plpl.analyzer import analyze
from plpl.pipeline import CATALOG, generate_verified
from plpl.llm import ScriptedLLM
from plpl.graph import to_dot
from plpl.interp import execute

EX = Path(__file__).parent.parent / "examples"


def src(name):
    s = (EX / name).read_text()
    return s if "step " in s else CATALOG + "\n" + s


def codes(name):
    return [d.error_code for d in analyze(parse(src(name)))]


def test_valid_examples_pass():
    for n in ("valid_1_support.pl", "valid_2_intake.pl", "valid_3_polish.pl"):
        assert codes(n) == [], n


def test_type_mismatch_with_hint():
    d = analyze(parse(src("invalid_type_mismatch.pl")))
    assert [x.error_code for x in d] == ["E002"]
    assert "s.text" in d[0].hint


def test_bad_branch():
    d = analyze(parse(src("invalid_branch.pl")))
    assert [x.error_code for x in d] == ["E003"] and "angry" in d[0].message


def test_undefined_step_suggestion():
    d = analyze(parse(src("invalid_undefined.pl")))
    assert d[0].error_code == "E001" and "summarize" in d[0].hint


def test_retry_range():
    assert codes("invalid_retry.pl") == ["E004"]


def test_syntax_error_has_position():
    try:
        parse(src("syntax_error.pl"))
        assert False
    except ParseError as e:
        assert e.line > 0 and "expected" in e.message


def test_repair_loop_converges():
    bad = "workflow w(doc: Text) {\n s = summarize(doc)\n l = classify(s)\n}"
    good = "workflow w(doc: Text) {\n s = summarize(doc)\n l = classify(s.text)\n}"
    r = generate_verified("x", ScriptedLLM([bad, good]), "a", repair=True)
    assert r.ok and len(r.attempts) == 2
    r2 = generate_verified("x", ScriptedLLM([bad, good]), "a", repair=False)
    assert not r2.ok and len(r2.attempts) == 1


def test_dot_and_dry_run():
    p = parse(src("valid_1_support.pl"))
    assert "digraph" in to_dot(p)
    t = execute(p, {"doc": "hi"}, None, {"summarize.sentiment": "negative"})
    assert any(x.get("step") == "escalate" for x in t)
