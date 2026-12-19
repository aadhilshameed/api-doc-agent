"""render: write the markdown document. Code only, no model. The layout itself is in
render_document.py, which the single agent uses too."""
import os

from api_doc_agent.orchestrated.state import RunState
from api_doc_agent.render_document import render_document


def render_node(state: RunState):
    entries = [entry for worker_output in state["results"] for entry in worker_output.documented_items]
    facts_by_file = {file["path"]: file["facts"] for file in state["kept_files"]}
    text = render_document(entries, facts_by_file, state["root"], state.get("dropped", []))

    path = os.path.join(state["root"], "api_documentation.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return {"document_path": path}
