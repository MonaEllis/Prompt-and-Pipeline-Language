"""Compact, readable view of the AST for presentations."""
from .ast_nodes import *
from .analyzer import render


def _arg(a):
    return render(a) if isinstance(a, Ref) else repr(a.value)


def tree(program):
    wf = program.workflow
    steps = {s.name: s for s in program.steps}
    params = ", ".join(f"{p.name}: {p.type}" for p in wf.params)
    out = [f"Program ({len(program.types)} types, {len(program.steps)} steps declared)",
           f"└─ Workflow {wf.name}({params})"]

    def walk(stmts, prefix):
        for i, st in enumerate(stmts):
            last = i == len(stmts) - 1
            branch, pad = ("└─ ", "   ") if last else ("├─ ", "│  ")
            if isinstance(st, Assign):
                s = steps.get(st.call.step)
                args = ", ".join(_arg(a) for a in st.call.args)
                out.append(f"{prefix}{branch}Assign {st.var} = Call {st.call.step}({args})" + (f"  : {s.ret}" if s else ""))
            else:
                c = st.cond
                out.append(f"{prefix}{branch}If {render(c.left)} {c.op} {c.right.value!r}")
                out.append(f"{prefix}{pad}├─ then")
                walk(st.then, prefix + pad + "│  ")
                if st.orelse:
                    out.append(f"{prefix}{pad}└─ else")
                    walk(st.orelse, prefix + pad + "   ")

    walk(wf.body, "   ")
    return "\n".join(out)
