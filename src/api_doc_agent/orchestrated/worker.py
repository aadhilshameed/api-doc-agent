"""worker: one Luna call per batch, in parallel. Each worker sees only its own files."""
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Send

from api_doc_agent.orchestrated.models import worker_model
from api_doc_agent.orchestrated.state import RunState, WorkerInput
from api_doc_agent.orchestrated.usage import call_with_usage
from api_doc_agent.orchestrated.prompt import WORKER_PROMPT
from api_doc_agent.orchestrated.schema import WorkerOutput


def worker_node(worker_input: WorkerInput):
    # Python reads the files, so the worker needs no tools and its context never grows
    parts = []
    for path in worker_input["files"]:
        with open(path, encoding="utf-8") as f:
            parts.append(f"=== FILE: {path} ===\n{f.read()}")
    files_text = "\n\n".join(parts)

    worker_output, record = call_with_usage(
        worker_model, WorkerOutput,
        [SystemMessage(content=WORKER_PROMPT), HumanMessage(content=files_text)],
        "worker",
    )

    batch = set(worker_input["files"])
    for item in worker_output.documented_items:     # an item is one function or class
        if item.file not in batch:
            print(f"Worker named a file outside its batch: {item.file}")

    # wrapped in a list, because the reducer adds lists together
    return {"results": [worker_output], "usage": [record]}


def send_batches_to_workers(state: RunState):
    """Conditional edge: one Send per batch, so one worker per batch."""
    return [Send("worker_node", {"files": batch}) for batch in state["batches"]]
