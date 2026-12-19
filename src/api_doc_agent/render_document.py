"""render_document: turn documented entries and code facts into the markdown document. Code only, no model.

Both agents use this, so both documents have the same layout. For every entry:
    ### name (kind)
    the signature, from code
    the summary, from the model
    parameters: name, type and default from code, what it is for from the model
    returns and raises, from the model
    methods, each the same way, then the methods inherited from other classes in the project
"""
import os
import re


def module_name(path, root):
    """src/click/core.py under the repo root becomes click.core, the name users import it by."""
    parts = os.path.normpath(os.path.relpath(path, root)).split(os.sep)
    if parts[0] == "src":                    # src/ is a folder, not part of the import name
        parts = parts[1:]
    parts[-1] = os.path.splitext(parts[-1])[0]
    if parts[-1] == "__init__" and len(parts) > 1:   # a package's __init__.py is the package itself
        parts = parts[:-1]
    return ".".join(parts)


def section_anchor(section):
    """The link target GitHub gives a heading: lowercase, punctuation removed, spaces become hyphens."""
    text = re.sub(r"[^a-z0-9 _-]", "", section.lower())
    return text.replace(" ", "-")


def merge_entries(entries):
    """One entry per (file, name). A retry can send a class again with only its missing methods,
    so the first entry is kept and only methods it does not have yet are added to it."""
    merged = {}
    for entry in entries:
        key = (entry.file, entry.name)
        if key not in merged:
            merged[key] = entry.model_copy(deep=True)
            continue
        have = {m.name for m in merged[key].methods}
        merged[key].methods += [m for m in entry.methods if m.name not in have]
    return list(merged.values())


def signature_block(signature):
    return ["```python", signature, "```", ""] if signature else []


def parameter_lines(label, code_parameters, documented):
    """One line per parameter in code order. A parameter the model did not describe still shows,
    marked as not described; a parameter the model made up does not show at all."""
    if not code_parameters:
        return []
    descriptions = {p.name: p.description for p in documented}
    lines = [f"**{label}:**", ""]
    for p in code_parameters:
        details = [p.type] if p.type else []
        if p.default:
            details.append(f"default `{p.default}`")
        bracket = f" ({', '.join(details)})" if details else ""
        lines.append(f"- `{p.shown_as}`{bracket}: {descriptions.get(p.name) or '*not described*'}")
    return lines + [""]


def returns_and_raises(returns, raises):
    lines = []
    if returns:
        lines += [f"**Returns:** {returns}", ""]
    if raises:
        lines += ["**Raises:**", ""] + [f"- {r}" for r in raises] + [""]
    return lines


def render_item(entry, fact):
    """One function, class or variable as markdown. fact is its NameFact from code_facts.py,
    or None for a name code could not read (then the model's parameter names are used as they are)."""
    kind = fact.kind if fact else entry.kind          # code knows the kind for sure
    lines = [f"### {entry.name} ({kind})", ""]
    lines += signature_block(fact.signature if fact else "")
    lines += [entry.summary, ""]
    if kind == "variable":                            # a variable has only a summary
        return "\n".join(lines + ["---", ""])

    label = "Constructor parameters" if kind == "class" else "Parameters"
    if fact:
        lines += parameter_lines(label, fact.parameters, entry.parameters)
    elif entry.parameters:
        lines += [f"**{label}:**", ""] + [f"- `{p.name}`: {p.description}" for p in entry.parameters] + [""]
    lines += returns_and_raises("" if kind == "class" else entry.returns, entry.raises)   # a class returns nothing

    # methods in the order the code defines them
    documented = {m.name: m for m in entry.methods}
    method_facts = fact.methods if fact else []
    order = [m.name for m in method_facts] or list(documented)
    facts_by_name = {m.name: m for m in method_facts}
    for name in order:
        method = documented.get(name)
        method_fact = facts_by_name.get(name)
        lines += [f"#### {name}", ""]
        lines += signature_block(method_fact.signature if method_fact else "")
        if method is None:
            lines += ["*Not documented.*", ""]
            continue
        lines += [method.summary, ""]
        if method_fact:
            lines += parameter_lines("Parameters", method_fact.parameters, method.parameters)
        lines += returns_and_raises(method.returns, method.raises)

    for base, names in (fact.inherited.items() if fact else []):
        lines += [f"**Inherited from {base}:** " + ", ".join(f"`{n}`" for n in names), ""]

    lines += ["---", ""]
    return "\n".join(lines)


def left_out_section(dropped, root):
    """The files left out on purpose, with the reason for each, so a reader knows what is missing and why."""
    lines = ["## Left out", ""]
    if not dropped:
        return lines + ["No files were left out.", ""]
    lines += ["These files were not documented:", ""]
    for d in sorted(dropped, key=lambda d: d.path):
        lines.append(f"- `{os.path.relpath(d.path, root)}`: {d.reason}")
    return lines + [""]


def render_document(entries, facts_by_file, root, dropped=()):
    """The whole document: contents, one section per module, then what was left out.

    facts_by_file: path -> {name: NameFact}, from code_facts.read_code_facts.
    """
    by_section = {}
    for entry in merge_entries(entries):
        by_section.setdefault(module_name(entry.file, root), []).append(entry)

    parts = ["# API Documentation", "", "## Contents", ""]
    for section in sorted(by_section):
        parts.append(f"- [{section}](#{section_anchor(section)}) ({len(by_section[section])})")
    parts += ["- [Left out](#left-out)", ""]

    for section in sorted(by_section):
        parts += [f"## {section}", ""]
        for entry in sorted(by_section[section], key=lambda e: e.name.lower()):   # A and a sort together
            fact = facts_by_file.get(entry.file, {}).get(entry.name)
            parts.append(render_item(entry, fact))

    parts += left_out_section(dropped, root)
    return "\n".join(parts)
