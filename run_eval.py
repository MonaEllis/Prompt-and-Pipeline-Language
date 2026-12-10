"""Evaluation harness for plpl (Prompt and Pipeline Language). Run from the repo root.

  python run_eval.py                    # benchmark (a, b, a+repair, b+repair) + seeded analyzer test  [live Gemini]
  python run_eval.py --workflows        # also run the 3 workflows x 20 inputs live
  python run_eval.py --seeded-only      # analyzer test only (no network)
  python run_eval.py --selftest         # check the plumbing with a fake offline LLM (no network)

Writes results/results.json and results/summary.md (tables for the report).
Gemini responses are cached on disk (.cache/llm), so reruns are free.
"""
import argparse, json, os
from collections import Counter
from pathlib import Path

from plpl.ast_nodes import Assign, If
from plpl.pipeline import CATALOG, generate_verified, verify_text
from plpl.parser import parse
from plpl.analyzer import analyze
from plpl.llm import GeminiLLM, LLMResult
from plpl.interp import execute

EX = Path(__file__).parent / "examples"


def pct(n, d):
    return "n/a" if d == 0 else f"{100 * n / d:.1f}% ({n}/{d})"


def steps_used(stmts):
    out = set()
    for st in stmts:
        if isinstance(st, Assign):
            out.add(st.call.step)
        elif isinstance(st, If):
            out |= steps_used(st.then) | steps_used(st.orelse)
    return out


# ---------------------------------------------------------------- benchmark
CONFIGS = {"a": ("a", False), "b": ("b", False), "c_a": ("a", True), "c_b": ("b", True)}


def run_benchmark(bench, llm):
    results = {}
    for name, (cond, repair) in CONFIGS.items():
        rows = []
        for item in bench:
            try:
                res = generate_verified(item["prompt"], llm, cond, repair)
            except Exception as e:  # e.g. an API error: record it, keep going
                rows.append({"id": item["id"], "kind": item["kind"], "workflow": item["workflow"], "crash": repr(e)[:200]})
                continue
            first = res.attempts[0].diagnostics
            used = steps_used(res.program.workflow.body) if res.ok else set()
            rows.append({
                "id": item["id"], "kind": item["kind"], "workflow": item["workflow"], "trap": item["trap"],
                "first_syntax_ok": not any(d.phase in ("syntax", "schema") for d in first),
                "first_verified": not first,
                "verified": res.ok,
                "retries_used": len(res.attempts) - 1,
                "success": res.ok and set(item["expect_steps"]) <= used,
                "tokens": res.tokens,
                "first_codes": [d.error_code for d in first],
                "final_codes": [d.error_code for d in res.attempts[-1].diagnostics],
            })
        results[name] = rows
        print(f"config {name}: {len(rows)} prompts done", flush=True)
    return results


def table_main(results):
    labels = {"a": "(a) Free-text DSL", "b": "(b) Schema JSON", "c_a": "(c) a + repair", "c_b": "(c) b + repair"}
    L = ["| Metric | " + " | ".join(labels[k] for k in results) + " |", "| --- |" + " --- |" * len(results)]

    def row(name, f):
        L.append(f"| {name} | " + " | ".join(f(r) for r in results.values()) + " |")

    ok = lambda rs: [r for r in rs if "crash" not in r]
    row("Syntax pass rate (first attempt)", lambda rs: pct(sum(r["first_syntax_ok"] for r in ok(rs)), len(ok(rs))))
    row("Fully verified on first attempt", lambda rs: pct(sum(r["first_verified"] for r in ok(rs)), len(ok(rs))))
    row("Verified after repair (final)", lambda rs: pct(sum(r["verified"] for r in ok(rs)), len(ok(rs))))
    row("Task success (verified and expected steps)", lambda rs: pct(sum(r["success"] for r in ok(rs)), len(ok(rs))))
    row("First-attempt failures on valid prompts", lambda rs: pct(sum(not r["first_verified"] for r in ok(rs) if r["kind"] == "valid"), sum(r["kind"] == "valid" for r in ok(rs))))
    row("First-attempt failures on trap prompts", lambda rs: pct(sum(not r["first_verified"] for r in ok(rs) if r["kind"] == "adversarial"), sum(r["kind"] == "adversarial" for r in ok(rs))))
    row("Mean tokens per prompt", lambda rs: str(round(sum(r["tokens"] for r in ok(rs)) / max(len(ok(rs)), 1), 1)))
    row("API crashes", lambda rs: str(sum("crash" in r for r in rs)))
    return L


def table_convergence(results):
    L = ["| Retry | (c) a + repair fixed | (c) a + repair cumulative | (c) b + repair fixed | (c) b + repair cumulative |", "| --- | --- | --- | --- | --- |"]
    cols = {}
    for k in ("c_a", "c_b"):
        rs = [r for r in results[k] if "crash" not in r]
        failed_first = [r for r in rs if not r["first_verified"]]
        cum, col = 0, []
        for n in (1, 2, 3):
            fixed = sum(r["verified"] and r["retries_used"] == n for r in failed_first)
            cum += fixed
            col.append((fixed, pct(cum, len(failed_first))))
        cols[k] = col
    for i, n in enumerate((1, 2, 3)):
        L.append(f"| {n} | {cols['c_a'][i][0]} | {cols['c_a'][i][1]} | {cols['c_b'][i][0]} | {cols['c_b'][i][1]} |")
    return L


def table_workflow(results):
    L = ["| Workflow | " + " | ".join(f"{k} verified" for k in results) + " |", "| --- |" + " --- |" * len(results)]
    for wf in ("extraction", "classification", "summarize_critique"):
        cells = []
        for rs in results.values():
            rs = [r for r in rs if "crash" not in r and r["workflow"] == wf]
            cells.append(pct(sum(r["verified"] for r in rs), len(rs)))
        L.append(f"| {wf} | " + " | ".join(cells) + " |")
    return L


def table_codes(results):
    L = ["| First-attempt error code | " + " | ".join(results) + " |", "| --- |" + " --- |" * len(results)]
    cnt = {k: Counter(c for r in rs if "crash" not in r for c in r["first_codes"]) for k, rs in results.items()}
    for code in sorted(set().union(*cnt.values())):
        L.append(f"| {code} | " + " | ".join(str(cnt[k][code]) for k in results) + " |")
    return L


# ---------------------------------------------------------------- seeded analyzer test
SEEDED = [  # (expected code, workflow text appended to the catalog)
    ("E001", "workflow w(doc: Text) {\n  s = summarise(doc)\n}"),
    ("E001", "workflow w(doc: Text) {\n  l = classify(t)\n}"),
    ("E001", "workflow w(doc: Text) {\n  s = translate(doc)\n}"),
    ("E002", "workflow w(doc: Text) {\n  s = summarize(doc)\n  l = classify(s)\n}"),
    ("E002", "workflow w(doc: Text) {\n  l = classify(doc)\n  c = critique(l)\n}"),
    ("E002", "workflow w(doc: Text) {\n  e = extract(doc)\n  t = escalate(e)\n}"),
    ("E003", "workflow w(doc: Text) {\n  s = summarize(doc)\n  if s.sentiment == \"angry\" {\n    t = escalate(doc)\n  }\n}"),
    ("E003", "workflow w(doc: Text) {\n  l = classify(doc)\n  if l.priority == \"high\" {\n    t = escalate(doc)\n  }\n}"),
    ("E003", "workflow w(doc: Text) {\n  s = summarize(doc)\n  if s.sentiment > 5 {\n    t = escalate(doc)\n  }\n}"),
    ("E004", "step slow(doc: Text) -> Summary retry 9\nworkflow w(doc: Text) {\n  s = slow(doc)\n}"),
    ("E005", "workflow w(draft: Text) {\n  r = rewrite(draft)\n}"),
    ("E005", "workflow w(doc: Text) {\n  s = summarize(doc, doc)\n}"),
    ("E006", "workflow w(doc: PDF) {\n  s = summarize(doc)\n}"),
    ("S001", "workflow w(doc: Text) {\n  s = summarize(doc\n}"),
    ("S001", "workflow w(doc: Text) {\n  s = summarize(doc)\n"),
]


def run_seeded():
    rows = []
    for code, text in SEEDED:
        _, diags = verify_text(text)
        got = [d.error_code for d in diags]
        rows.append({"expected": code, "got": got, "caught": bool(got), "code_ok": code in got})
    valid = []
    for f in sorted(EX.glob("valid_*.pl")):
        _, diags = verify_text(f.read_text())
        valid.append({"file": f.name, "accepted": not diags})
    return rows, valid


def table_seeded(rows, valid):
    L = ["| Error code | Programs | Rejected | Correct code reported |", "| --- | --- | --- | --- |"]
    for code in sorted({r["expected"] for r in rows}):
        rs = [r for r in rows if r["expected"] == code]
        L.append(f"| {code} | {len(rs)} | {sum(r['caught'] for r in rs)} | {sum(r['code_ok'] for r in rs)} |")
    L.append(f"| **All** | {len(rows)} | {sum(r['caught'] for r in rows)} | {sum(r['code_ok'] for r in rows)} |")
    L += ["", f"Valid example programs accepted: {sum(v['accepted'] for v in valid)}/{len(valid)}"]
    return L


# ---------------------------------------------------------------- workflows x 20 inputs (live)
class Metered:
    """Wraps the LLM used by the executor: counts schema validity, retries (max 2) and tokens."""
    def __init__(self, llm, max_retries=2):
        self.llm, self.max_retries = llm, max_retries
        self.calls = self.first_valid = self.failed_first = self.recovered = self.tokens = self.retry_tokens = 0

    def _ok(self, schema, text):
        try:
            schema.model_validate_json(text)
            return True
        except Exception:
            return False

    def generate(self, prompt, schema=None):
        res = self.llm.generate(prompt, schema=schema)
        self.tokens += res.prompt_tokens + res.completion_tokens
        if schema is None:
            return res
        self.calls += 1
        ok = self._ok(schema, res.text)
        if ok:
            self.first_valid += 1
            return res
        self.failed_first += 1
        for i in range(1, self.max_retries + 1):
            res = self.llm.generate(prompt + f"\n(Retry {i}: return valid JSON that matches the schema exactly.)", schema=schema)
            t = res.prompt_tokens + res.completion_tokens
            self.tokens += t
            self.retry_tokens += t
            if self._ok(schema, res.text):
                self.recovered += 1
                break
        return res


SUBJECTS = ["the mobile app", "my invoice", "the login page", "a refund", "the shipping label", "the dashboard", "my subscription", "the checkout"]
ISSUES = ["keeps crashing and I am very upset", "was charged twice, please fix it", "works great, thank you", "is confusing and I cannot find the settings",
          "has been broken since the update and nobody replies"]
DRAFT_TOPICS = ["our quarterly results", "the new hiring policy", "a product launch plan", "the office move", "a customer apology",
                "the security checklist", "a team update", "the budget request", "a training schedule", "the release notes"]


def inputs_for(workflow):
    if workflow == "summarize_critique":
        return [f"Draft message about {t}. {'We think it is fine.' if i % 2 else 'It might be too long and unclear.'}" for i, t in enumerate(DRAFT_TOPICS * 2)][:20]
    return [f"Hello, {s} {ISSUES[i % len(ISSUES)]}. Contact: Alex Kim at Northwind Ltd." for i, s in enumerate(SUBJECTS * 3)][:20]


WORKFLOW_FILES = {"extraction": "valid_2_intake.pl", "classification": "valid_1_support.pl", "summarize_critique": "valid_3_polish.pl"}


def run_workflows(llm):
    out = {}
    for wf, fname in WORKFLOW_FILES.items():
        src = (EX / fname).read_text()
        prog = parse(src if "step " in src else CATALOG + "\n" + src)
        assert not analyze(prog), f"{fname} should verify"
        param = prog.workflow.params[0].name
        m, done = Metered(llm), 0
        for text in inputs_for(wf):
            try:
                execute(prog, {param: text}, m)
                done += 1
            except Exception:
                pass
        out[wf] = {"runs": 20, "completed": done, "schema_calls": m.calls, "first_try_valid": m.first_valid,
                   "failed_first": m.failed_first, "recovered": m.recovered, "tokens": m.tokens, "retry_tokens": m.retry_tokens}
        print(f"workflow {wf}: {done}/20 completed", flush=True)
    return out


def table_workflows(w):
    L = ["| Workflow | Runs completed | Schema validity (first try) | Retry recovery | Token overhead from retries | Tokens per run |", "| --- | --- | --- | --- | --- | --- |"]
    for wf, d in w.items():
        L.append(f"| {wf} | {d['completed']}/{d['runs']} | {pct(d['first_try_valid'], d['schema_calls'])} | "
                 f"{pct(d['recovered'], d['failed_first']) if d['failed_first'] else 'no failures'} | "
                 f"{pct(d['retry_tokens'], d['tokens'])} | {round(d['tokens'] / d['runs'], 1)} |")
    return L


# ---------------------------------------------------------------- selftest
class FakeLLM:
    """Offline stand-in used by --selftest. Fails some first attempts, then repairs."""
    GOOD = "workflow w(doc: Text) {\n  s = summarize(doc)\n}"
    BAD = "workflow w(doc: Text) {\n  s = summarise(doc)\n}"
    GOOD_JSON = json.dumps({"name": "w", "params": [{"name": "doc", "type": "Text"}], "body": [{"var": "s", "step": "summarize", "args": [{"ref": "doc"}]}]})

    def generate(self, prompt, schema=None):
        text = self.GOOD_JSON if schema else (self.GOOD if "previous answer" in prompt or len(prompt) % 3 else self.BAD)
        return LLMResult(text, prompt_tokens=len(prompt) // 4, completion_tokens=len(text) // 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", default="benchmark.json")
    ap.add_argument("--out", default="results")
    ap.add_argument("--workflows", action="store_true", help="also run 3 workflows x 20 inputs live")
    ap.add_argument("--seeded-only", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    data, md = {}, []

    srows, svalid = run_seeded()
    data["seeded"] = {"rows": srows, "valid": svalid}
    md += ["## Analyzer test on seeded errors", ""] + table_seeded(srows, svalid) + [""]

    if not a.seeded_only:
        bench = json.load(open(a.benchmark))
        llm = FakeLLM() if a.selftest else GeminiLLM()
        results = run_benchmark(bench, llm)
        data["benchmark"] = results
        md += ["## Benchmark results", ""] + table_main(results) + ["", "## Repair convergence", ""] + table_convergence(results)
        md += ["", "## Verified rate by workflow", ""] + table_workflow(results) + ["", "## First-attempt error codes", ""] + table_codes(results) + [""]
        if a.workflows and not a.selftest:
            w = run_workflows(llm)
            data["workflows"] = w
            md += ["## Workflows x 20 inputs (live)", ""] + table_workflows(w) + [""]
        if hasattr(llm, "total_prompt"):
            md += [f"Live API tokens this run (uncached calls only): prompt {llm.total_prompt}, completion {llm.total_completion}", ""]
    json.dump(data, open(os.path.join(a.out, "results.json"), "w"), indent=2)
    open(os.path.join(a.out, "summary.md"), "w").write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
