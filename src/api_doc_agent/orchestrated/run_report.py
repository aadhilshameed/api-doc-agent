"""run report: save what happened in a run to run_report.json, next to the document. Code only, no model."""
import json
import os
from datetime import datetime

from api_doc_agent.orchestrated.usage import cost_of


def write_run_report(state, wall_seconds):
    usage = state.get("usage", [])
    report = {
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "root": state["root"],
        "wall_seconds": round(wall_seconds, 1),
        "total_cost": round(sum(cost_of(record) for record in usage), 4),
        "files_scanned": len(state.get("files", [])),
        "files_kept": len(state.get("kept_files", [])),
        "dropped_by_terra": [dropped.model_dump() for dropped in state.get("dropped", [])],
        "batches": state.get("batches", []),
        "check": state.get("check_report", {}),
        "retries_used": state.get("retries_used", 0),
        "retry_history": state.get("retry_history", []),
        "usage": [dict(record, cost=round(cost_of(record), 6)) for record in usage],
        "document_path": state.get("document_path"),
    }
    path = os.path.join(state["root"], "run_report.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return path
