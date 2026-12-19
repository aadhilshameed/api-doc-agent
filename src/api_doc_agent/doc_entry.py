"""doc_entry: the shape of one documented item, as the model returns it. Both agents use it.

Only the meaning is here. The signature, types and defaults come from code_facts.py."""
from typing import Literal

from pydantic import BaseModel, Field


class ParameterDoc(BaseModel):
    name: str = Field(description="the parameter's name exactly as written in the code, without * or **")
    description: str = Field(description="what the parameter is for")


class MethodDoc(BaseModel):
    name: str = Field(description="the method's name, exactly as listed")
    summary: str = Field(description="what it does, in one sentence")
    parameters: list[ParameterDoc]
    returns: str = Field(description="what it returns; empty when it returns nothing")
    raises: list[str] = Field(description="each exception it raises itself with a raise statement, and the condition that causes it")


class DocEntry(BaseModel):
    file: str = Field(description="the path of the file this is defined in, exactly as given")
    name: str = Field(description="the name of the function, class or variable, exactly as listed")
    kind: Literal["function", "class", "variable"]
    summary: str = Field(description="what it does or is for, in one sentence")
    parameters: list[ParameterDoc] = Field(description="for a function its parameters, for a class its constructor's; empty for a variable")
    returns: str = Field(description="what a function returns; empty for a class or a variable")
    raises: list[str] = Field(description="each exception it (or a class's constructor) raises itself with a raise statement, and the condition that causes it")
    methods: list[MethodDoc] = Field(description="the methods listed for a class, and only those; empty for a function or a variable")
