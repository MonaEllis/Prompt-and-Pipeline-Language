"""Compile a verified workflow to a Graphviz DAG (DOT text, optionally rendered)."""
import subprocess
from .ast_nodes import *
from .analyzer import render


def to_dot(program):
    wf, lines, n = program.workflow, ["digraph workflow {", "  rankdir=LR; node [shape=box, style=rounded];"], [0]
    owner = {}
    for p in wf.params:
        nid = f"in_{p.name}"
        lines.append(f'  {nid} [label="input {p.name}: {p.type}", shape=oval];')
        owner[p.name] = nid
    steps = {s.name: s for s in program.steps}

    def new(prefix):
        n[0] += 1
        return f"{prefix}{n[0]}"

    def walk(stmts, guard, env):
        for st in stmts:
            if isinstance(st, Assign):
                nid = new("s")
                s = steps.get(st.call.step)
                args = ", ".join(render(a) if isinstance(a, Ref) else repr(a.value) for a in st.call.args)
                lines.append(f'  {nid} [label="{st.var} = {st.call.step}({args})\\n-> {s.ret if s else "?"}"];')
                for a in st.call.args:
                    if isinstance(a, Ref) and a.var in env:
                        lines.append(f"  {env[a.var]} -> {nid};")
                if guard:
                    lines.append(f'  {guard[0]} -> {nid} [style=dashed, label="{guard[1]}"];')
                env[st.var] = nid
            else:
                cid = new("c")
                c = st.cond
                lines.append(f'  {cid} [label="if {render(c.left)} {c.op} {c.right.value!r}", shape=diamond];')
                if c.left.var in env:
                    lines.append(f"  {env[c.left.var]} -> {cid};")
                walk(st.then, (cid, "then"), dict(env))
                walk(st.orelse, (cid, "else"), dict(env))

    walk(wf.body, None, dict(owner))
    lines.append("}")
    return "\n".join(lines)


def render_png(dot_text, path):
    try:
        subprocess.run(["dot", "-Tpng", "-o", path], input=dot_text.encode(), check=True)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False
