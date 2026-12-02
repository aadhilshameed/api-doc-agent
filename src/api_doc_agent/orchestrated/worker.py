"""worker: one Luna call per batch, in parallel. Each worker sees only its own files.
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


def warn_outside_batch(worker_output, paths):
    batch = set(paths)
    for item in worker_output.documented_items:     # an item is one function or class
        if item.file not in batch:
            print(f"Worker named a file outside its batch: {item.file}")


def worker_node(worker_input: WorkerInput):
    worker_output, record = call_with_usage(
        worker_model, WorkerOutput,
        [SystemMessage(content=WORKER_PROMPT), HumanMessage(content=read_files(worker_input["files"]))],
        "worker",
    )
    warn_outside_batch(worker_output, worker_input["files"])
    # wrapped in a list, because the reducer adds lists together
    return {"results": [worker_output], "usage": [record]}


def retry_worker_node(retry_input: RetryInput):
    missing_names_by_file = retry_input["missing_names_by_file"]
    names_list = "\n".join(f"- {path}: {', '.join(names)}" for path, names in missing_names_by_file.items())
    message = read_files(retry_input["files"]) + "\n\nNames to document:\n" + names_list

    worker_output, record = call_with_usage(
        worker_model, WorkerOutput,
        [SystemMessage(content=RETRY_PROMPT), HumanMessage(content=message)],
        "retry",
    )
    # keep only what was asked for, matched by file and name, so nothing is documented twice
    worker_output.documented_items = [
        item for item in worker_output.documented_items
        if item.name in missing_names_by_file.get(item.file, [])
    ]
    warn_outside_batch(worker_output, retry_input["files"])
    return {"results": [worker_output], "usage": [record]}


def send_batches_to_workers(state: RunState):
    """Conditional edge: one Send per batch, so one worker per batch."""
    return [Send("worker_node", {"files": batch}) for batch in state["batches"]]
