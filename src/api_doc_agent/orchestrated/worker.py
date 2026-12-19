"""worker: one Luna call per batch, in parallel. Each worker sees only its own files and the names to document.
retry worker: one Luna call per file that still has names missing after check."""
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Send

from api_doc_agent.orchestrated.models import worker_model
from api_doc_agent.orchestrated.state import RetryInput, RunState, WorkerInput
from api_doc_agent.orchestrated.usage import call_with_usage
from api_doc_agent.orchestrated.prompt import RETRY_PROMPT, WORKER_PROMPT
from api_doc_agent.orchestrated.schema import WorkerOutput


def read_files(paths):
    # Python reads the files, so the worker needs no tools and its context never grows
    parts = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            parts.append(f"=== FILE: {path} ===\n{f.read()}")
    return "\n\n".join(parts)


def names_to_document(names_by_file):
    """The list at the end of a worker's message: one line per file with its names."""
    lines = "\n".join(f"- {path}: {', '.join(names)}" for path, names in names_by_file.items())
    return "\n\nNames to document:\n" + lines


def keep_only_asked_for(worker_output, names_by_file):
    """Drop any entry that was not on the list, matched by file and name, so nothing extra or doubled gets in."""
    worker_output.documented_items = [
        item for item in worker_output.documented_items
        if item.name in names_by_file.get(item.file, [])
    ]


def warn_outside_batch(worker_output, paths):
    batch = set(paths)
    for item in worker_output.documented_items:     # an item is one function or class
        if item.file not in batch:
            print(f"Worker named a file outside its batch: {item.file}")


def worker_node(worker_input: WorkerInput):
    names_by_file = worker_input["names_by_file"]
    message = read_files(worker_input["files"]) + names_to_document(names_by_file)
    worker_output, record = call_with_usage(
        worker_model, WorkerOutput,
        [SystemMessage(content=WORKER_PROMPT), HumanMessage(content=message)],
        "worker",
    )
    warn_outside_batch(worker_output, worker_input["files"])
    keep_only_asked_for(worker_output, names_by_file)
    # wrapped in a list, because the reducer adds lists together
    return {"results": [worker_output], "usage": [record]}


def retry_worker_node(retry_input: RetryInput):
    missing_names_by_file = retry_input["missing_names_by_file"]
    message = read_files(retry_input["files"]) + names_to_document(missing_names_by_file)

    worker_output, record = call_with_usage(
        worker_model, WorkerOutput,
        [SystemMessage(content=RETRY_PROMPT), HumanMessage(content=message)],
        "retry",
    )
    warn_outside_batch(worker_output, retry_input["files"])
    keep_only_asked_for(worker_output, missing_names_by_file)
    return {"results": [worker_output], "usage": [record]}


def send_batches_to_workers(state: RunState):
    """Conditional edge: one Send per batch, so one worker per batch, with the names to document in each file."""
    names_by_path = {file["path"]: file["public_names"] for file in state["kept_files"]}
    return [Send("worker_node", {"files": batch, "names_by_file": {path: names_by_path[path] for path in batch}})
            for batch in state["batches"]]
