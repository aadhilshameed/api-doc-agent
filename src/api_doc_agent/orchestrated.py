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


#for f in scan_repo(r"C:\Users\shadh\Desktop\projects\vocab-mcp"):
#    print(f)



#state, scan node and plan node
load_dotenv()

class RunState(TypedDict):
    #typeddict 
    root: str               # the folder being documented
    files: list[dict]       # what scan found: path and public names
    kept_files: list[dict]  # what survives Terra's decision
    dropped: list           # what Terra dropped, with reasons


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
BATCH_BUDGET = 150_000   # characters per batch, roughly 37k tokens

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


state = {"root": r"C:\Users\shadh\Desktop\projects\api-doc-agent"}

state.update(scan_node(state))

state.update(plan_node(state))
print("Kept:", [file["path"] for file in state["kept_files"]])

state.update(batch_node(state))
print("Batches:", state["batches"])