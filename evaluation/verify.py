"""
Verification helpers for the API documentation agent.

These are the checks used to produce the numbers in the README. They take
arguments rather than reading globals, so they work on any run and any repo.

    from verify import summarise, check_names, token_usage, tool_calls

    messages = agent.invoke({"messages": [HumanMessage(content="...")]})

    summarise("/content/click/api_doc.md")
    check_names("/content/click/api_doc.md",
                ["Command", "Group", "Option", "Context"])
    token_usage(messages)
    tool_calls(messages)
"""

import os
import re


def _headings(doc_path):
    """Return the ### heading names in a document, with any (function) or
    (class) label stripped off."""
    with open(doc_path, encoding="utf-8") as f:
        raw = re.findall(r"^### (.+)$", f.read(), re.M)

    names = []
    for line in raw:
        name = line.strip().strip("`").strip()
        for suffix in ("(function)", "(class)", "(method)", "(constant)"):
            if name.lower().endswith(suffix):
                name = name[: -len(suffix)].strip()
                break
        names.append(name.strip("`").strip())
    return names


def summarise(doc_path):
    """Print a quick sanity check on a generated document.

    Reports the entry count, any private names that leaked through, any
    duplicated headings, and how many entries are classes.
    """
    if not os.path.exists(doc_path):
        print(f"no document at {doc_path}")
        return None

    with open(doc_path, encoding="utf-8") as f:
        text = f.read()

    names = _headings(doc_path)
    labelled = re.findall(r"^### (.+)$", text, re.M)
    categories = re.findall(r"^## (.+)$", text, re.M)
    private = [n for n in names if n.startswith("_")]
    dupes = sorted({n for n in names if names.count(n) > 1})
    classes = [n for n in labelled if "(class)" in n.lower()]

    print(f"document   : {doc_path}")
    print(f"size       : {os.path.getsize(doc_path)} bytes, {text.count(chr(10))} lines")
    print(f"entries    : {len(names)}  ({len(classes)} classes)")
    print(f"categories : {len(categories)}")
    print(f"private    : {private if private else 'none'}")
    print(f"duplicates : {dupes if dupes else 'none'}")

    return {
        "entries": len(names),
        "classes": len(classes),
        "categories": len(categories),
        "private": private,
        "duplicates": dupes,
        "names": names,
    }


def check_names(doc_path, expected):
    """Check that every name in `expected` appears in the document.

    Prints which are present and which are missing, and returns the list of
    missing names.
    """
    if not os.path.exists(doc_path):
        print(f"no document at {doc_path}")
        return list(expected)

    names = set(_headings(doc_path))
    missing = [n for n in expected if n not in names]

    for n in expected:
        print(f"  {'ok  ' if n in names else 'MISS'}  {n}")

    print(f"\n{len(expected) - len(missing)} of {len(expected)} present")
    return missing


def token_usage(messages):
    """Sum the input and output tokens reported by the API across a run.

    `messages` is the dict returned by agent.invoke(), or the message list
    itself. Returns (input_tokens, output_tokens).
    """
    items = messages["messages"] if isinstance(messages, dict) else messages

    total_in = 0
    total_out = 0
    for m in items:
        usage = getattr(m, "usage_metadata", None)
        if usage:
            total_in += usage.get("input_tokens", 0)
            total_out += usage.get("output_tokens", 0)

    print(f"input  : {total_in:,}")
    print(f"output : {total_out:,}")
    print(f"total  : {total_in + total_out:,}")
    return total_in, total_out


def tool_calls(messages, show_args=True):
    """Print every tool call made during a run, in order.

    Useful when a run costs more calls than expected: it shows exactly which
    files were read and which were skipped.
    """
    items = messages["messages"] if isinstance(messages, dict) else messages

    count = 0
    for m in items:
        for call in getattr(m, "tool_calls", None) or []:
            count += 1
            if show_args:
                arg = call["args"].get("path", "")
                print(f"{call['name']:<12} {arg}")
            else:
                print(call["name"])

    print(f"\n{count} tool calls")
    return count
