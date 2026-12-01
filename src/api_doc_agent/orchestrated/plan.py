"""plan: the orchestrator. Terra decides which files are not part of the public API."""
from langchain_core.messages import HumanMessage, SystemMessage

from api_doc_agent.orchestrated.models import orchestrator_model
from api_doc_agent.orchestrated.state import RunState
from api_doc_agent.orchestrated.usage import call_with_usage
from api_doc_agent.orchestrated.prompt import PLAN_PROMPT
from api_doc_agent.orchestrated.schema import PlanOutput


def plan_node(state: RunState):
    if not state["files"]:
        print("Scan found no files with public names, so there is nothing to plan.")
        return {"kept_files": [], "dropped": []}

    # Terra sees one line per file: the path and its public names, never the code
    file_list = "\n".join(
        f"{file['path']}: {', '.join(file['public_names'])}" for file in state["files"]
    )
    plan_output, record = call_with_usage(
        orchestrator_model, PlanOutput,
        [SystemMessage(content=PLAN_PROMPT), HumanMessage(content=file_list)],
        "plan",
    )

    # a model can make up a path, so only trust paths it was actually given
    given_paths = {file["path"] for file in state["files"]}
    dropped = []
    for d in plan_output.dropped:
        if d.path in given_paths:
            dropped.append(d)
            print(f"Dropped {d.path}: {d.reason}")
        else:
            print(f"Terra named a file that was never given: {d.path}")

    dropped_paths = {d.path for d in dropped}
    kept = [file for file in state["files"] if file["path"] not in dropped_paths]
    return {"kept_files": kept, "dropped": dropped, "usage": [record]}
