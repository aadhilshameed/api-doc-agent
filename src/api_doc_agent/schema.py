from pydantic import BaseModel, Field
from typing import Literal


#Plan - terra model response
class DroppedFile(BaseModel):
    path: str = Field(description="the file path exactly as given")
    reason: str = Field(description="why this file is not part of the public API")

class PlanOutput(BaseModel):
    dropped: list[DroppedFile]


#worker - Luna, one call per batch
class ParameterDoc(BaseModel):
    name: str = Field(description="the parameter's name as written in the code")
    type: str = Field(description="the kind of value this parameter takes, exactly as written in the code; empty if the code does not write it")
    description: str = Field(description="what the parameter is for")

class MethodDoc(BaseModel):
    name: str = Field(description="the method's name")
    summary: str = Field(description="what it does, in one sentence")
    parameters: list[ParameterDoc]
    returns: str = Field(description="what it returns")
    raises: list[str] = Field(description="each exception it raises itself with a raise statement, and the condition that causes it")


class DocEntry(BaseModel):
    file: str = Field(description="the path of the file this is defined in, exactly as given")
    name: str = Field(description="the name of the function or class")
    kind: Literal["function", "class"]
    category: str = Field(description="two or three words naming the area of the code")
    summary: str = Field(description="what it does or is for, in one sentence")
    parameters: list[ParameterDoc] = Field(description="for a function its parameters, for a class its constructor's")
    returns: str = Field(description="what a function returns; empty for a class")
    raises: list[str] = Field(description="each exception it raises itself with a raise statement, and the condition that causes it")
    methods: list[MethodDoc] = Field(description="public methods of a class; empty for a function")

class WorkerOutput(BaseModel):
    documented_items: list[DocEntry]


#merge - Luna -> giving a common category name. PROBLEM: (eg: math utils, math operations)
class CategoryMapping(BaseModel):
    original: str = Field(description="a category name exactly as given")
    final: str = Field(description="the name it should appear under in the document")

class MergeOutput(BaseModel):
    mappings: list[CategoryMapping]
