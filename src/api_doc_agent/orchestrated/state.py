"""The shapes the graph passes around."""
import operator
from typing import Annotated

from typing_extensions import TypedDict

from api_doc_agent.orchestrated.schema import WorkerOutput


class RunState(TypedDict):
    root: str                     # the folder being documented
    files: list[dict]             # what scan found: path, public names, and code facts (signatures, methods)
    kept_files: list[dict]        # what survives Terra's decision
    dropped: list                 # what Terra dropped, with reasons
    batches: list[list[str]]      # the kept paths, grouped into batches
    results: Annotated[list[WorkerOutput], operator.add]   # one WorkerOutput per worker or retry worker
    check_report: dict            # what check found: missing, extra, private and duplicate names
    retries_used: int             # how many retries have run so far; the loop stops at MAX_RETRIES
    retry_history: Annotated[list[dict], operator.add]     # one entry per retry: what was sent, what got fixed
    document_path: str            # where the finished document was written
    usage: Annotated[list[dict], operator.add]             # one record per model call: tokens and seconds


class WorkerInput(TypedDict):
    files: list[str]                              # the paths in this one batch
    names_by_file: dict[str, dict[str, list[str]]]   # file path -> {public name: the methods to document (empty if not a class)}


class RetryInput(TypedDict):
    files: list[str]                              # the files in this one retry batch
    missing_names_by_file: dict[str, dict[str, list[str]]]   # file path -> {name: its missing methods}, for what no worker documented
