"""Canonical AST (Pydantic). Built by the parser (Condition a) or from Gemini JSON (Condition b)."""
from typing import Literal, Optional, Union
from pydantic import BaseModel, Field

PRIMS = {"Text", "Int", "Float", "Bool"}


class Node(BaseModel):
    line: int = 0
    col: int = 0


class FieldType(Node):
    kind: Literal["prim", "named", "enum"] = "prim"
    name: Optional[str] = None
    values: list[str] = Field(default_factory=list)


class TypeDecl(Node):
    name: str
    fields: dict[str, FieldType] = Field(default_factory=dict)


class Param(Node):
    name: str
    type: str


class StepDecl(Node):
    name: str
    params: list[Param] = Field(default_factory=list)
    ret: str = "Text"
    retries: int = 1


class Ref(Node):
    kind: Literal["ref"] = "ref"
    var: str
    path: list[str] = Field(default_factory=list)


class Lit(Node):
    kind: Literal["lit"] = "lit"
    value: Union[str, int]


class Call(Node):
    step: str
    args: list[Union[Ref, Lit]] = Field(default_factory=list)


class Assign(Node):
    kind: Literal["assign"] = "assign"
    var: str
    call: Call


class Cond(Node):
    left: Ref
    op: str
    right: Lit


class If(Node):
    kind: Literal["if"] = "if"
    cond: Cond
    then: list[Union[Assign, "If"]] = Field(default_factory=list)
    orelse: list[Union[Assign, "If"]] = Field(default_factory=list)


If.model_rebuild()


class Workflow(Node):
    name: str
    params: list[Param] = Field(default_factory=list)
    body: list[Union[Assign, If]] = Field(default_factory=list)


class Program(BaseModel):
    types: list[TypeDecl] = Field(default_factory=list)
    steps: list[StepDecl] = Field(default_factory=list)
    workflow: Optional[Workflow] = None
