"""render: write the markdown document. Code only, no model."""
import os
import re

from api_doc_agent.orchestrated.state import RunState


def render_item(item):
    """One function, class or variable as markdown. Not a node, render_node calls it."""
    # the section heading already names the module, so the entry heading needs only the name
    lines = [f"### {item.name} ({item.kind})", "", item.summary, ""]

    if item.parameters:
        label = "Constructor parameters" if item.kind == "class" else "Parameters"
        lines.append(f"**{label}:**")
        lines.append("")   # a list needs a blank line before it
        for p in item.parameters:
            type_text = f" ({p.type})" if p.type else ""
            lines.append(f"- `{p.name}`{type_text}: {p.description}")
        lines.append("")
    if item.returns:
        lines += [f"**Returns:** {item.returns}", ""]
    if item.raises:
        lines.append("**Raises:**")
        lines.append("")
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
            lines += ["", "**Raises:**", ""] + [f"- {r}" for r in m.raises]
        lines.append("")

    lines += ["---", ""]
    return "\n".join(lines)


def section_anchor(section):
    """The link target GitHub gives a heading: lowercase, punctuation removed, spaces become hyphens."""
    text = re.sub(r"[^a-z0-9 _-]", "", section.lower())
    return text.replace(" ", "-")


def module_name(path, root):
    """src/click/core.py under the repo root becomes click.core, the name users import it by."""
    parts = os.path.normpath(os.path.relpath(path, root)).split(os.sep)
    if parts[0] == "src":                    # src/ is a folder, not part of the import name
        parts = parts[1:]
    parts[-1] = os.path.splitext(parts[-1])[0]
    if parts[-1] == "__init__" and len(parts) > 1:   # a package's __init__.py is the package itself
        parts = parts[:-1]
    return ".".join(parts)


def left_out_section(state):
    """The files the plan dropped, with Terra's reason for each, so a reader knows what is missing and why."""
    lines = ["## Left out", ""]
    dropped = state.get("dropped", [])
    if not dropped:
        return lines + ["No files were left out.", ""]
    lines += ["These files were not documented:", ""]
    for d in sorted(dropped, key=lambda d: d.path):
        lines.append(f"- `{os.path.relpath(d.path, state['root'])}`: {d.reason}")
    return lines + [""]


def render_node(state: RunState):
    # one section per module, like Sphinx and pdoc
    by_section = {}
    for worker_output in state["results"]:
        for item in worker_output.documented_items:
            section = module_name(item.file, state["root"])
            by_section.setdefault(section, []).append(item)

    parts = ["# API Documentation", ""]

    # table of contents: one link per section, with how many items it holds
    parts += ["## Contents", ""]
    for section in sorted(by_section):
        parts.append(f"- [{section}](#{section_anchor(section)}) ({len(by_section[section])})")
    parts.append("- [Left out](#left-out)")
    parts.append("")

    for section in sorted(by_section):
        parts += [f"## {section}", ""]
        # sorted, because workers finish in any order
        for item in sorted(by_section[section], key=lambda item: item.name.lower()):   # A and a sort together
            parts.append(render_item(item))

    parts += left_out_section(state)

    path = os.path.join(state["root"], "api_documentation.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    return {"document_path": path}
