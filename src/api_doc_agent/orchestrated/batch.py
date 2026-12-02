"""batch: group the kept files into batches that fit one worker. Code only, no model."""
import os

from api_doc_agent.orchestrated.state import RunState

BATCH_BUDGET = 150_000   # characters per batch, roughly 37k tokens. Lower it only to test fan-out.


def pack_into_batches(paths):
    """Fill each batch with files until the next one would go over BATCH_BUDGET."""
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
    return batches


def batch_node(state: RunState):
    # sorted, so the same repo always gives the same batches on any machine
    paths = sorted(file["path"] for file in state["kept_files"])
    return {"batches": pack_into_batches(paths)}
