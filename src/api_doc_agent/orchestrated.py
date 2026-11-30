#scan node's function
import ast
import os

#typedict, plan node, scan node
from typing_extensions import TypedDict
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from api_doc_agent.prompt import PLAN_PROMPT
from api_doc_agent.schema import PlanOutput

#worker node imports
import operator # operator.add - to put the outputs of all the workers together
from typing import Annotated
from api_doc_agent.schema import WorkerOutput
from api_doc_agent.prompt import WORKER_PROMPT

#merge node imports
from api_doc_agent.schema import MergeOutput
from api_doc_agent.prompt import MERGE_PROMPT

#graph
from langgraph.graph import StateGraph, START, END
from langgraph.types import Send

SKIP_FOLDERS = {"node_modules", "build", "dist", "docs", "examples", "example",
                "demo", "samples", "benchmarks", "tests", "test"}
TOOLING_FILES = {"setup.py", "conf.py", "noxfile.py", "conftest.py"}


def is_test_file(filename):
    return filename.startswith("test_") or filename.endswith("_test.py")


def is_private_file(filename):
    # _helpers.py is private, but __init__.py and __main__.py are not
    return filename.startswith("_") and not filename.startswith("__")


def public_names(path):
    """Names of public functions and classes defined at the top of a file."""
    try:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
    except (SyntaxError, UnicodeDecodeError) as e:
        print(f"Could not parse {path}: {e}")
        return []

    names = []
    for node in tree.body:          # tree.body is only the top level, not inside functions
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_") and node.name != "main":
                names.append(node.name)
    return names


def scan_repo(root):
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames
            if not d.startswith(".")
            and d not in SKIP_FOLDERS
            and not os.path.exists(os.path.join(dirpath, d, "pyvenv.cfg"))
        ]
        for filename in filenames:
            if not filename.endswith(".py"):
                continue
            if is_test_file(filename) or is_private_file(filename) or filename in TOOLING_FILES:
                continue
            path = os.path.join(dirpath, filename)
            names = public_names(path)
            if names:               # no public names means nothing to document
                files.append({"path": path, "public_names": names})
    return files
    

#state, scan node and plan node
load_dotenv()

class RunState(TypedDict):
    #typeddict 
    root: str               # the folder being documented
    files: list[dict]       # what scan found: path and public names
    kept_files: list[dict]  # what survives Terra's decision
    dropped: list           # what Terra dropped, with reasons
    batches: list[list[str]]
    results: Annotated[list[WorkerOutput], operator.add]
    sections: dict[str, str]   # worker's category -> final section name, written by merge, read by render
    document_path: str      # where the finished document was written


orchestrator_model = ChatOpenAI(
    model="gpt-6.1-terra",
    use_responses_api=True,
    reasoning={"effort": "medium"},
    max_retries=3,
)


def scan_node(state: RunState):
    return {"files": scan_repo(state["root"])}


def plan_node(state: RunState):
    file_list = "\n".join(
        f"{f['path']}: {', '.join(f['public_names'])}" for f in state["files"]
    )
    planner = orchestrator_model.with_structured_output(PlanOutput, strict = True)
    #how pydantic structured schema is passed in Langchain
    #we are wrapping the model with the pydantic schema
    
    plan_output = planner.invoke([SystemMessage(content=PLAN_PROMPT),
                           HumanMessage(content=file_list)])
    #plan_output is a PlanOutput, and plan_output.dropped is the list inside it.                
                          #filelist is passed as the user prompt

    given_paths = {f["path"] for f in state["files"]}
    dropped = []
    for d in plan_output.dropped:
        if d.path in given_paths:
            dropped.append(d)
            print(f"Dropped {d.path}: {d.reason}")
        else:
            print(f"Terra named a file that was never given: {d.path}")

    dropped_paths = {d.path for d in dropped}
    kept = [f for f in state["files"] if f["path"] not in dropped_paths]
    return {"kept_files": kept, "dropped": dropped}


#batch node - old list 
BATCH_BUDGET = 5_000   # test value, use 150_000 for real repos

def batch_node(state: RunState):
    paths = sorted(file["path"] for file in state["kept_files"])
#sorting files based on their path-> gets sorted alphabetically 
# windows does in automatically in os.walk but linux - not guaranteed

    batches, current, used = [], [], 0
    for path in paths:
        size = os.path.getsize(path)
        if current and used + size > BATCH_BUDGET:
            batches.append(current)
            current, used = [], 0
        current.append(path)
        used += size
    if current:
        batches.append(current)
    return {"batches": batches}


worker_model = ChatOpenAI(
    model="gpt-6-luna",
    use_responses_api=True,
    reasoning={"effort": "high"},
    max_retries=3,
)

class WorkerInput(TypedDict):
    files: list[str]          # the paths in this one batch

def worker_node(worker_input: WorkerInput):

    parts = []
    for path in worker_input["files"]:
        with open(path, encoding="utf-8") as f:
            parts.append(f"=== FILE: {path} ===\n{f.read()}")
    files_text = "\n\n".join(parts)

    documenter = worker_model.with_structured_output(WorkerOutput, strict=True)
    worker_output = documenter.invoke([SystemMessage(content=WORKER_PROMPT),
                                       HumanMessage(content=files_text)])


    batch = set(worker_input["files"])
    for item in worker_output.documented_items: #an entry is a function or a class - check the pydantic schema
        if item.file not in batch:
            print(f"Worker named a file outside its batch: {item.file}")

    return {"results": [worker_output]}


#send each batch to each workernode- conditional edge
def send_batches_to_workers(state: RunState):
    return [Send("worker_node", {"files": batch}) for batch in state["batches"]]

#merge node

merge_model = ChatOpenAI(
    model="gpt-6-luna",
    use_responses_api=True,
    reasoning={"effort": "medium"},
    max_retries=3,
)

def merge_node(state: RunState):
    # every category, with the items filed under it
    categories = {}
    for worker_output in state["results"]:
        for item in worker_output.documented_items:
            categories.setdefault(item.category, []).append(f"- {item.name}: {item.summary}")

    category_text = "\n\n".join(
        f"Category: {name}\n" + "\n".join(lines) for name, lines in categories.items()
    )

    merger = merge_model.with_structured_output(MergeOutput, strict=True)
    merge_output = merger.invoke([SystemMessage(content=MERGE_PROMPT),
                                  HumanMessage(content=category_text)])

    sections = {mapping.original: mapping.final for mapping in merge_output.mappings}

    # code checks that every category came back exactly once
    for name in set(categories) - set(sections):
        print(f"Merge left out a category, keeping its own name: {name}")
        sections[name] = name
    for name in set(sections) - set(categories):
        print(f"Merge named a category that was never given: {name}")
        del sections[name]

    return {"sections": sections}


#render functions and render node

def render_item(item):
    module = os.path.splitext(os.path.basename(item.file))[0]
    lines = [f"### {module}.{item.name} ({item.kind})", "", item.summary, ""]

    if item.parameters:
        label = "Constructor parameters" if item.kind == "class" else "Parameters"
        lines.append(f"**{label}:**")
        for p in item.parameters:
            type_text = f" ({p.type})" if p.type else ""
            lines.append(f"- `{p.name}`{type_text}: {p.description}")
        lines.append("")
    if item.returns:
        lines += [f"**Returns:** {item.returns}", ""]
    if item.raises:
        lines.append("**Raises:**")
        lines += [f"- {r}" for r in item.raises]
        lines.append("")

    for m in item.methods:
        lines += [f"#### {m.name}", "", m.summary, ""]
        for p in m.parameters:
            type_text = f" ({p.type})" if p.type else ""
            lines.append(f"- `{p.name}`{type_text}: {p.description}")
        if m.returns:
            lines += ["", f"**Returns:** {m.returns}"]
        if m.raises:
            lines += ["", "**Raises:**"] + [f"- {r}" for r in m.raises]
        lines.append("")

    lines += ["---", ""]
    return "\n".join(lines)

def render_node(state: RunState):
    by_section = {}
    for worker_output in state["results"]:
        for item in worker_output.documented_items:
            section = state["sections"][item.category]
            by_section.setdefault(section, []).append(item)

    parts = ["# API Documentation", ""]
    for section in sorted(by_section):
        parts += [f"## {section}", ""]
        for item in sorted(by_section[section], key=operator.attrgetter("file", "name")):
            parts.append(render_item(item))

    path = os.path.join(state["root"], "api_documentation.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    return {"document_path": path}


#buiding the blueprint for the graph
graph_builder = StateGraph(RunState)

#adding the nodes
graph_builder.add_node("scan_node", scan_node)
graph_builder.add_node("plan_node", plan_node)
graph_builder.add_node("batch_node", batch_node)
graph_builder.add_node("worker_node", worker_node)
graph_builder.add_node("merge_node", merge_node)
graph_builder.add_node("render_node", render_node)


#connecting with edges
graph_builder.add_edge(START, "scan_node")
graph_builder.add_edge("scan_node", "plan_node")
graph_builder.add_edge("plan_node", "batch_node")
graph_builder.add_conditional_edges("batch_node", send_batches_to_workers, ["worker_node"])
graph_builder.add_edge("worker_node", "merge_node")
graph_builder.add_edge("merge_node", "render_node")
graph_builder.add_edge("render_node", END)


#graph is created. if there is any error in the graph, it will throw an error
graph = graph_builder.compile()

final_state = None
for mode, chunk in graph.stream({"root": r"C:\Users\shadh\Desktop\projects\api-doc-agent"},
                                stream_mode=["updates", "values"]):
    if mode == "updates":
        print("finished:", ", ".join(chunk.keys()))
    else:
        final_state = chunk

item_count = sum(len(w.documented_items) for w in final_state["results"])
print(f"\n{len(final_state['results'])} workers, {item_count} items")

print("\nSections:")
for original, final in final_state["sections"].items():
    print(f"{original}  ->  {final}")

print("\nWritten to", final_state["document_path"])

r"""
state = {"root": r"C:\Users\shadh\Desktop\projects\api-doc-agent"}

state.update(scan_node(state))
state.update(plan_node(state))
print("Kept:", [file["path"] for file in state["kept_files"]])

state.update(batch_node(state))
print("Batches:", state["batches"])

result = worker_node({"files": state["batches"][0]})
for item in result["results"][0].documented_items:
    print(item.category, "|", item.file.split("\\")[-1], "|", item.name, f"({item.kind})")"""