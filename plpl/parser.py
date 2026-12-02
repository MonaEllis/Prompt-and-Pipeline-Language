"""Hand-written lexer + recursive-descent parser. Grammar: GRAMMAR.ebnf"""
import re
from dataclasses import dataclass
from .ast_nodes import *

KEYWORDS = {"type", "step", "workflow", "if", "else", "retry"}
TOKEN_RE = re.compile(r'''
    (?P<ws>[ \t\r]+) | (?P<nl>\n) | (?P<comment>\#[^\n]*)
  | (?P<string>"[^"\n]*") | (?P<int>-?\d+) | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>->|==|!=|<=|>=|[{}(),:.=|<>])
''', re.X)


class ParseError(Exception):
    def __init__(self, message, line, col, hint=""):
        super().__init__(message)
        self.message, self.line, self.col, self.hint = message, line, col, hint


@dataclass
class Tok:
    kind: str
    text: str
    line: int
    col: int


def tokenize(src):
    pos, line, line_start, toks = 0, 1, 0, []
    while pos < len(src):
        m = TOKEN_RE.match(src, pos)
        if not m:
            raise ParseError(f"unexpected character {src[pos]!r}", line, pos - line_start + 1,
                             "remove or replace this character")
        kind, text, col = m.lastgroup, m.group(), pos - line_start + 1
        if kind == "nl":
            line, line_start = line + 1, m.end()
        elif kind not in ("ws", "comment"):
            if kind == "name" and text in KEYWORDS:
                kind = "kw"
            toks.append(Tok(kind, text, line, col))
        pos = m.end()
    toks.append(Tok("eof", "<end of input>", line, pos - line_start + 1))
    return toks


class Parser:
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i]

    def next(self):
        tok = self.t[self.i]
        if tok.kind != "eof":
            self.i += 1
        return tok

    def at(self, text):
        tok = self.peek()
        return tok.kind in ("kw", "op") and tok.text == text

    def fail(self, expected):
        tok = self.peek()
        raise ParseError(f"expected {expected} but found {tok.text!r}", tok.line, tok.col,
                         f"insert or fix {expected} here")

    def expect(self, text):
        if not self.at(text):
            self.fail(f"'{text}'")
        return self.next()

    def expect_kind(self, kind, what):
        if self.peek().kind != kind:
            self.fail(what)
        return self.next()

    # program = { type_decl | step_decl } , workflow
    def program(self, require_workflow=True):
        types, steps, wf = [], [], None
        while self.peek().kind != "eof":
            if self.at("type"):
                types.append(self.type_decl())
            elif self.at("step"):
                steps.append(self.step_decl())
            elif self.at("workflow"):
                if wf:
                    tok = self.peek()
                    raise ParseError("only one workflow is allowed", tok.line, tok.col, "merge the workflows")
                wf = self.workflow()
            else:
                self.fail("'type', 'step' or 'workflow'")
        if wf is None and require_workflow:
            tok = self.peek()
            raise ParseError("missing workflow block", tok.line, tok.col,
                             "add: workflow name(param: Type) { ... }")
        return Program(types=types, steps=steps, workflow=wf)

    def type_decl(self):
        kw = self.expect("type")
        name = self.expect_kind("name", "a type name").text
        self.expect("{")
        fields = {}
        while True:
            ftok = self.expect_kind("name", "a field name")
            self.expect(":")
            fields[ftok.text] = self.field_type()
            if self.at(","):
                self.next()
                if self.at("}"):
                    break
            else:
                break
        self.expect("}")
        return TypeDecl(name=name, fields=fields, line=kw.line, col=kw.col)

    def field_type(self):
        tok = self.peek()
        if tok.kind == "string":
            values = [self.next().text[1:-1]]
            while self.at("|"):
                self.next()
                values.append(self.expect_kind("string", "a string literal").text[1:-1])
            return FieldType(kind="enum", values=values, line=tok.line, col=tok.col)
        name = self.expect_kind("name", "a type name or enum of strings").text
        return FieldType(kind="prim" if name in PRIMS else "named", name=name, line=tok.line, col=tok.col)

    def params(self):
        out = []
        self.expect("(")
        while not self.at(")"):
            n = self.expect_kind("name", "a parameter name")
            self.expect(":")
            t = self.expect_kind("name", "a type name")
            out.append(Param(name=n.text, type=t.text, line=n.line, col=n.col))
            if self.at(","):
                self.next()
            elif not self.at(")"):
                self.fail("',' or ')'")
        self.expect(")")
        return out

    def step_decl(self):
        kw = self.expect("step")
        name = self.expect_kind("name", "a step name").text
        params = self.params()
        self.expect("->")
        ret = self.expect_kind("name", "a return type").text
        retries = 1
        if self.at("retry"):
            self.next()
            retries = int(self.expect_kind("int", "an integer").text)
        return StepDecl(name=name, params=params, ret=ret, retries=retries, line=kw.line, col=kw.col)

    def workflow(self):
        kw = self.expect("workflow")
        name = self.expect_kind("name", "a workflow name").text
        params = self.params()
        body = self.block()
        return Workflow(name=name, params=params, body=body, line=kw.line, col=kw.col)

    def block(self):
        self.expect("{")
        stmts = [self.stmt()]
        while not self.at("}"):
            stmts.append(self.stmt())
        self.expect("}")
        return stmts

    def stmt(self):
        tok = self.peek()
        if self.at("if"):
            self.next()
            cond = self.cond()
            then = self.block()
            orelse = []
            if self.at("else"):
                self.next()
                orelse = self.block()
            return If(cond=cond, then=then, orelse=orelse, line=tok.line, col=tok.col)
        if tok.kind == "name":
            self.next()
            self.expect("=")
            return Assign(var=tok.text, call=self.call(), line=tok.line, col=tok.col)
        self.fail("a statement (assignment or 'if')")

    def call(self):
        tok = self.expect_kind("name", "a step name")
        self.expect("(")
        args = []
        while not self.at(")"):
            args.append(self.expr())
            if self.at(","):
                self.next()
            elif not self.at(")"):
                self.fail("',' or ')'")
        self.expect(")")
        return Call(step=tok.text, args=args, line=tok.line, col=tok.col)

    def ref(self):
        tok = self.expect_kind("name", "a variable name")
        path = []
        while self.at("."):
            self.next()
            path.append(self.expect_kind("name", "a field name").text)
        return Ref(var=tok.text, path=path, line=tok.line, col=tok.col)

    def literal(self):
        tok = self.peek()
        if tok.kind == "string":
            self.next()
            return Lit(value=tok.text[1:-1], line=tok.line, col=tok.col)
        if tok.kind == "int":
            self.next()
            return Lit(value=int(tok.text), line=tok.line, col=tok.col)
        self.fail("a string or integer literal")

    def expr(self):
        return self.ref() if self.peek().kind == "name" else self.literal()

    def cond(self):
        left = self.ref()
        tok = self.peek()
        if not (tok.kind == "op" and tok.text in ("==", "!=", "<", ">", "<=", ">=")):
            self.fail("a comparison operator (==, !=, <, >, <=, >=)")
        self.next()
        return Cond(left=left, op=tok.text, right=self.literal(), line=left.line, col=left.col)


def parse(source, require_workflow=True):
    return Parser(tokenize(source)).program(require_workflow)
