"""Generate-verify-repair pipeline. Condition a: free-text DSL. Condition b: schema-constrained JSON.
Condition c: either one with the repair loop (max 3 retries)."""
import json, re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional
from pydantic import BaseModel
from .ast_nodes import *
from .parser import parse, ParseError
from .analyzer import analyze, Diagnostic

CATALOG = (Path(__file__).parent / "catalog.pl").read_text()

SPEC = """You write workflows in a small typed language. Syntax:
workflow name(doc: Text) {
  s = summarize(doc)
  if s.sentiment == "negative" {
    t = escalate(doc)
  } else {
    l = classify(s.text)
  }
}
Rules: only call declared steps, pass arguments of the exact declared types, use fields that exist,
and compare enum fields only with their allowed string values."""


class ParamJSON(BaseModel):
    name: str
    type: str


class ArgJSON(BaseModel):
    ref: Optional[str] = None
    literal: Optional[str] = None


class GuardJSON(BaseModel):
    ref: str
    op: Literal["==", "!=", "<", ">", "<=", ">="]
    value: str


class StmtJSON(BaseModel):
    var: str
    step: str
    args: list[ArgJSON]
    guard: Optional[GuardJSON] = None


class WorkflowJSON(BaseModel):
    name: str
    params: list[ParamJSON]
    body: list[StmtJSON]


@dataclass
class Attempt:
    output: str
    diagnostics: list
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class RunResult:
    ok: bool
    program: Optional[Program]
    request: str
    condition: str
    repair: bool
    attempts: list = field(default_factory=list)

    @property
    def tokens(self):
        return sum(a.prompt_tokens + a.completion_tokens for a in self.attempts)


def _val(s):
    return int(s) if re.fullmatch(r"-?\d+", s.strip()) else s


def _ref(s):
    parts = s.split(".")
    return Ref(var=parts[0], path=parts[1:])


def program_from_json(base, wf):
    body = []
    for st in wf.body:
        args = [_ref(a.ref) if a.ref else Lit(value=_val(a.literal or "")) for a in st.args]
        assign = Assign(var=st.var, call=Call(step=st.step, args=args))
        if st.guard:
            g = st.guard
            body.append(If(cond=Cond(left=_ref(g.ref), op=g.op, right=Lit(value=_val(g.value))), then=[assign]))
        else:
            body.append(assign)
    return Program(types=base.types, steps=base.steps,
                   workflow=Workflow(name=wf.name, params=[Param(name=p.name, type=p.type) for p in wf.params], body=body))


def strip_fences(text):
    return re.sub(r"^```[a-z]*\n|\n```\s*$", "", text.strip())


OFFSET = CATALOG.count("\n") + 1


def verify_text(workflow_text):
    try:
        prog = parse(CATALOG + "\n" + strip_fences(workflow_text))
    except ParseError as e:
        return None, [Diagnostic(phase="syntax", error_code="S001", message=e.message, hint=e.hint, line=max(e.line - OFFSET, 0))]
    diags = analyze(prog)
    for d in diags:
        d.line = max(d.line - OFFSET, 0) if d.line else 0
    return prog, diags


def verify_json(text):
    try:
        wf = WorkflowJSON.model_validate_json(text)
    except Exception as e:
        return None, [Diagnostic(phase="schema", error_code="S002", message=f"JSON does not match schema: {str(e)[:200]}", hint="return the exact fields requested")]
    prog = program_from_json(parse(CATALOG, require_workflow=False), wf)
    return prog, analyze(prog)


def build_prompt(request, condition):
    out = "Return only a JSON object for the workflow." if condition == "b" else "Return only the workflow block, no declarations, no commentary."
    return f"{SPEC}\n\nAvailable declarations:\n{CATALOG}\n\nRequest: {request}\n{out}"


def repair_prompt(base, previous, diags):
    fb = json.dumps([d.model_dump() for d in diags], indent=2)
    return f"{base}\n\nYour previous answer:\n{previous}\n\nIt failed verification with these diagnostics:\n{fb}\nFix every error and return the corrected answer only."


def generate_verified(request, llm, condition="a", repair=False, max_retries=3):
    base = build_prompt(request, condition)
    prompt, attempts = base, []
    for _ in range((max_retries if repair else 0) + 1):
        res = llm.generate(prompt, schema=WorkflowJSON if condition == "b" else None)
        prog, diags = verify_json(res.text) if condition == "b" else verify_text(res.text)
        attempts.append(Attempt(res.text, diags, res.prompt_tokens, res.completion_tokens))
        if not diags:
            return RunResult(True, prog, request, condition, repair, attempts)
        prompt = repair_prompt(base, res.text, diags)
    return RunResult(False, None, request, condition, repair, attempts)
