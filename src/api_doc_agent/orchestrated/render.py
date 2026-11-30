"""render: write the markdown document. Code only, no model."""
import operator
import os

from api_doc_agent.orchestrated.state import RunState


def render_item(item):
    """One function or class as markdown. Not a node, render_node calls it."""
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
        # sorted, because workers finish in any order
        for item in sorted(by_section[section], key=operator.attrgetter("file", "name")):
            parts.append(render_item(item))

    path = os.path.join(state["root"], "api_documentation.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    return {"document_path": path}
