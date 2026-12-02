"""Executor: runs a verified workflow. Dry-run simulates step outputs; live calls Gemini with response_schema."""
import json
from typing import Literal
from pydantic import create_model
from .ast_nodes import *

PY = {"Text": str, "Int": int, "Float": float, "Bool": bool}
FAKE = {"Text": "sample text", "Int": 5, "Float": 0.9, "Bool": True}


def schema_for(tname, types):
    if tname in PY:
        return create_model("Out_" + tname, value=(PY[tname], ...))
    fields = {}
    for fname, ft in types[tname].fields.items():
        if ft.kind == "prim":
            py = PY[ft.name]
        elif ft.kind == "enum":
            py = Literal[tuple(ft.values)]
        else:
            py = schema_for(ft.name, types)
        fields[fname] = (py, ...)
    return create_model(tname, **fields)


def fake(tname, types, step, overrides):
    if tname in FAKE:
        return FAKE[tname]
    out = {}
    for fname, ft in types[tname].fields.items():
        if ft.kind == "enum":
            out[fname] = overrides.get(f"{step}.{fname}", ft.values[0])
        elif ft.kind == "prim":
            out[fname] = overrides.get(f"{step}.{fname}", FAKE[ft.name])
        else:
            out[fname] = fake(ft.name, types, step, overrides)
    return out


def get(env, ref):
    v = env[ref.var]
    for f in ref.path:
        v = v[f]
    return v


def holds(cond, env):
    l, r = get(env, cond.left), cond.right.value
    return {"==": l == r, "!=": l != r, "<": l < r, ">": l > r, "<=": l <= r, ">=": l >= r}[cond.op]


def execute(program, inputs, llm=None, overrides=None):
    types, steps = {t.name: t for t in program.types}, {s.name: s for s in program.steps}
    env, trace, overrides = dict(inputs), [], overrides or {}

    def run(stmts):
        for st in stmts:
            if isinstance(st, Assign):
                s = steps[st.call.step]
                args = [get(env, a) if isinstance(a, Ref) else a.value for a in st.call.args]
                if llm is None:
                    out = fake(s.ret, types, s.name, overrides)
                else:
                    prompt = f"Perform step '{s.name}' with inputs {json.dumps(dict(zip([p.name for p in s.params], args)))}. Return JSON for type {s.ret}."
                    data = json.loads(llm.generate(prompt, schema=schema_for(s.ret, types)).text)
                    out = data["value"] if s.ret in PY else data
                env[st.var] = out
                trace.append({"var": st.var, "step": s.name, "output": out})
            else:
                taken = holds(st.cond, env)
                trace.append({"branch": f"{st.cond.left.var}.{'.'.join(st.cond.left.path)} {st.cond.op} {st.cond.right.value!r}", "taken": taken})
                run(st.then if taken else st.orelse)

    run(program.workflow.body)
    return trace
