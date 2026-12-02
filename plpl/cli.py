import argparse, json, sys
from pathlib import Path
from .parser import parse, ParseError
from .analyzer import analyze, Diagnostic
from .graph import to_dot, render_png
from .interp import execute
from .pretty import tree
from .pipeline import CATALOG, generate_verified
from .llm import GeminiLLM, ScriptedLLM


OFFSET = [0]


def load(path):
    src = Path(path).read_text()
    if "step " in src:
        OFFSET[0] = 0
        return src
    OFFSET[0] = CATALOG.count("\n") + 1
    return CATALOG + "\n" + src


def fix_lines(diags):
    for d in diags:
        d.line = max(d.line - OFFSET[0], 0) if d.line else 0
    return diags


def diag_print(diags):
    for d in diags:
        print(json.dumps(d.model_dump(), indent=2))


def check_source(src):
    try:
        prog = parse(src)
    except ParseError as e:
        d = Diagnostic(phase="syntax", error_code="S001", message=e.message, hint=e.hint, line=e.line)
        return None, fix_lines([d])
    return prog, fix_lines(analyze(prog))


def cmd_parse(a):
    try:
        prog = parse(load(a.file))
        print(prog.model_dump_json(indent=2) if a.json else tree(prog))
    except ParseError as e:
        print(f"SYNTAX ERROR line {e.line - OFFSET[0]}, col {e.col}: {e.message}\n  hint: {e.hint}")
        return 1


def cmd_check(a):
    prog, diags = check_source(load(a.file))
    if diags:
        print(f"REJECTED ({len(diags)} diagnostic(s)):")
        diag_print(diags)
        return 1
    print("ACCEPTED: syntax and semantic checks passed")


def cmd_run(a):
    prog, diags = check_source(load(a.file))
    if diags:
        print("REJECTED, nothing executed:")
        diag_print(diags)
        return 1
    print("ACCEPTED")
    dot = to_dot(prog)
    Path("out").mkdir(exist_ok=True)
    Path("out/workflow.dot").write_text(dot)
    print("DAG written to out/workflow.dot" + (" and out/workflow.png" if render_png(dot, "out/workflow.png") else ""))
    llm = GeminiLLM() if a.live else None
    inputs = {p.name: a.input for p in prog.workflow.params}
    overrides = {"summarize.sentiment": "negative"} if a.negative else {}
    for t in execute(prog, inputs, llm, overrides):
        print(json.dumps(t))


def cmd_gen(a):
    res = generate_verified(a.request, GeminiLLM(), a.condition, a.repair)
    for i, at in enumerate(res.attempts):
        print(f"--- attempt {i+1}: {'OK' if not at.diagnostics else 'FAILED'} ({at.prompt_tokens}+{at.completion_tokens} tokens)")
        print(at.output)
        diag_print(at.diagnostics)
    print("RESULT:", "verified" if res.ok else "not verified", "| total tokens:", res.tokens)
    if res.ok:
        Path("out").mkdir(exist_ok=True)
        Path("out/generated.dot").write_text(to_dot(res.program))


BAD = "workflow w(doc: Text) {\n  s = summarize(doc)\n  l = classify(s)\n}"
GOOD = "workflow w(doc: Text) {\n  s = summarize(doc)\n  l = classify(s.text)\n}"


def cmd_offline(a):
    print("Offline demo: scripted 'Gemini' answers a wrong program first, then repairs it.\n")
    res = generate_verified("Summarize the document, then classify the summary", ScriptedLLM([BAD, GOOD]), "a", repair=True)
    for i, at in enumerate(res.attempts):
        print(f"--- attempt {i+1}: {'ACCEPTED' if not at.diagnostics else 'REJECTED'}")
        print(at.output)
        diag_print(at.diagnostics)
    print("\nFinal:", "verified after", len(res.attempts), "attempt(s)" if res.ok else "failed")


def main(argv=None):
    p = argparse.ArgumentParser(prog="plpl")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("parse", cmd_parse), ("check", cmd_check), ("run", cmd_run)):
        s = sub.add_parser(name)
        s.add_argument("file")
        if name == "parse":
            s.add_argument("--json", action="store_true", help="print the full raw AST as JSON")
        if name == "run":
            s.add_argument("--live", action="store_true", help="call Gemini for each step")
            s.add_argument("--negative", action="store_true", help="dry-run: force negative sentiment")
            s.add_argument("--input", default="The customer says the app crashed and they want a refund.")
        s.set_defaults(fn=fn)
    g = sub.add_parser("gen")
    g.add_argument("request")
    g.add_argument("--condition", choices=["a", "b"], default="a")
    g.add_argument("--repair", action="store_true")
    g.set_defaults(fn=cmd_gen)
    sub.add_parser("offline-demo").set_defaults(fn=cmd_offline)
    a = p.parse_args(argv)
    sys.exit(a.fn(a) or 0)
