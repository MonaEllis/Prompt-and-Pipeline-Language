"""Semantic analyzer: type/data-flow checks that produce structured diagnostics.
E001 undefined step/variable | E002 type mismatch | E003 invalid branch condition
E004 retry policy out of range (0-3) | E005 wrong argument count | E006 unknown type"""
from difflib import get_close_matches
from pydantic import BaseModel
from .ast_nodes import *


class Diagnostic(BaseModel):
    error_code: str
    message: str
    hint: str = ""
    phase: str = "semantic"
    line: int = 0


def ftype_str(ft):
    return "enum:" + "|".join(ft.values) if ft.kind == "enum" else ft.name


def is_enum(t):
    return t.startswith("enum:")


def show(t):
    return "one of " + ", ".join(repr(v) for v in t[5:].split("|")) if is_enum(t) else t


def compatible(actual, expected):
    return actual == expected or (is_enum(actual) and expected == "Text") or (actual == "Int" and expected == "Float")


def render(ref):
    return ".".join([ref.var] + ref.path)


class Analyzer:
    def __init__(self, prog):
        self.p = prog
        self.types = {t.name: t for t in prog.types}
        self.steps = {s.name: s for s in prog.steps}
        self.diags = []

    def err(self, code, msg, hint, node):
        self.diags.append(Diagnostic(error_code=code, message=msg, hint=hint, line=getattr(node, "line", 0)))

    def known(self, t):
        return t in PRIMS or t in self.types

    def run(self):
        for t in self.p.types:
            for fname, ft in t.fields.items():
                if ft.kind == "named" and ft.name not in self.types:
                    self.err("E006", f"field '{t.name}.{fname}' uses unknown type '{ft.name}'", "declare the type first", t)
        for s in self.p.steps:
            if not 0 <= s.retries <= 3:
                self.err("E004", f"step '{s.name}' has retry {s.retries}, outside the allowed range 0-3",
                         "use 'retry 0' to 'retry 3'", s)
            for q in s.params:
                if not self.known(q.type):
                    self.err("E006", f"parameter '{q.name}' of step '{s.name}' has unknown type '{q.type}'",
                             f"use one of: {', '.join(sorted(PRIMS | set(self.types)))}", s)
            if not self.known(s.ret):
                self.err("E006", f"step '{s.name}' returns unknown type '{s.ret}'",
                         f"use one of: {', '.join(sorted(PRIMS | set(self.types)))}", s)
        wf = self.p.workflow
        if wf:
            env = {}
            for q in wf.params:
                if not self.known(q.type):
                    self.err("E006", f"workflow parameter '{q.name}' has unknown type '{q.type}'", "use a declared type", wf)
                env[q.name] = q.type
            self.block(wf.body, env)
        return self.diags

    def ref_type(self, ref, env, ctx):
        if ref.var not in env:
            close = get_close_matches(ref.var, list(env), n=1)
            self.err("E001", f"undefined variable '{ref.var}'",
                     f"did you mean '{close[0]}'?" if close else "assign it from a step call or declare it as a workflow parameter", ref)
            return None
        cur, shown = env[ref.var], ref.var
        if cur == "?":
            return None
        for f in ref.path:
            if cur in self.types and f in self.types[cur].fields:
                cur, shown = ftype_str(self.types[cur].fields[f]), shown + "." + f
            else:
                avail = list(self.types[cur].fields) if cur in self.types else []
                self.err("E003" if ctx == "cond" else "E001", f"'{shown}' has no field '{f}'",
                         f"available fields: {', '.join(avail)}" if avail else f"'{shown}' is a {show(cur)} and has no fields", ref)
                return None
        return cur

    def expr_type(self, e, env):
        if isinstance(e, Lit):
            return "Int" if isinstance(e.value, int) else "Text"
        return self.ref_type(e, env, "arg")

    def call(self, call, env):
        s = self.steps.get(call.step)
        if not s:
            close = get_close_matches(call.step, list(self.steps), n=1)
            self.err("E001", f"undefined step '{call.step}'",
                     f"did you mean '{close[0]}'?" if close else f"available steps: {', '.join(self.steps)}", call)
            return None
        if len(call.args) != len(s.params):
            sig = ", ".join(f"{q.name}: {q.type}" for q in s.params)
            self.err("E005", f"step '{s.name}' takes {len(s.params)} argument(s) but {len(call.args)} given",
                     f"signature: {s.name}({sig})", call)
        for a, q in zip(call.args, s.params):
            t = self.expr_type(a, env)
            if t is None or compatible(t, q.type):
                continue
            hint = f"provide a value of type {q.type}"
            if isinstance(a, Ref) and t in self.types:
                for f, ft in self.types[t].fields.items():
                    if compatible(ftype_str(ft), q.type):
                        hint = f"pass {render(a)}.{f} instead"
                        break
            self.err("E002", f"step '{s.name}' expects '{q.name}: {q.type}' but got {show(t)}", hint, call)
        return s.ret

    def cond(self, c, env):
        lt = self.ref_type(c.left, env, "cond")
        if lt is None:
            return
        left, v = render(c.left), c.right.value
        litty = "Int" if isinstance(v, int) else "Text"
        if is_enum(lt):
            vals = lt[5:].split("|")
            if litty != "Text" or v not in vals:
                self.err("E003", f"'{left}' can only be {show(lt)}, not {v!r}", f"use one of: {', '.join(vals)}", c)
            elif c.op not in ("==", "!="):
                self.err("E003", f"operator '{c.op}' is not valid for enum '{left}'", "use == or !=", c)
        elif lt == "Text":
            if litty != "Text" or c.op not in ("==", "!="):
                self.err("E003", f"cannot compare Text '{left}' with {v!r} using '{c.op}'", "compare Text with a string using == or !=", c)
        elif lt in ("Int", "Float"):
            if litty != "Int":
                self.err("E003", f"cannot compare {lt} '{left}' with {v!r}", "compare numbers with an integer", c)
        else:
            flds = ", ".join(self.types[lt].fields) if lt in self.types else ""
            self.err("E003", f"cannot compare '{left}' of type {lt} directly", f"pick a field: {flds}" if flds else "unsupported type", c)

    def block(self, stmts, env):
        for st in stmts:
            if isinstance(st, Assign):
                env[st.var] = self.call(st.call, env) or "?"
            else:
                self.cond(st.cond, env)
                self.block(st.then, dict(env))
                self.block(st.orelse, dict(env))


def analyze(program):
    return Analyzer(program).run()
