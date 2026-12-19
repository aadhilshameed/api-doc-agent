"""check: compare what the workers documented with what scan found in the files Terra kept:
every public name, and every listed method of each class. Code only, no model.

Each thing to document is a (file, name, method) triple. method is "" for the name itself."""
import os
from collections import Counter

from langgraph.types import Send

from api_doc_agent.orchestrated.batch import pack_into_batches
from api_doc_agent.orchestrated.state import RunState

MAX_RETRIES = 2    # how many times missing names are sent back to a worker before giving up


def expected_triples(kept_files):
    expected = set()
    for file in kept_files:
        for name in file["public_names"]:
            expected.add((file["path"], name, ""))
            fact = file["facts"].get(name)
            for method in (fact.methods if fact else []):
                expected.add((file["path"], name, method.name))
    return expected


def documented_triples(worker_output):
    return [(item.file, item.name, method)
            for item in worker_output.documented_items
            for method in [""] + [m.name for m in item.methods]]


def check_node(state: RunState):
    expected = expected_triples(state["kept_files"])
    documented_set, duplicates = set(), set()
    for worker_output in state["results"]:
        triples = documented_triples(worker_output)
        documented_set |= set(triples)
        # only within one call: a retry sends a class again on purpose, to add its missing methods
        duplicates |= {t for t, n in Counter(triples).items() if n > 1}

    found = documented_set & expected
    report = {
        "expected_count": sum(1 for t in expected if not t[2]),        # names, as in earlier runs
        "documented_count": sum(1 for t in found if not t[2]),
        "expected_methods": sum(1 for t in expected if t[2]),
        "documented_methods": sum(1 for t in found if t[2]),
        "missing": sorted(expected - documented_set),       # scan found it, no worker documented it
        "extra": sorted(documented_set - expected),         # documented, but scan never listed it
        "private": sorted(t for t in documented_set if t[1].startswith("_")),
        "duplicates": sorted(duplicates),
    }
    # the first check has no report before it; every later check comes right after a retry
    if "check_report" not in state:
        return {"check_report": report, "retries_used": 0}

    retries_used = state["retries_used"] + 1
    sent = [tuple(t) for t in state["check_report"]["missing"]]   # what the retry was asked for
    still_missing = set(report["missing"])
    history_entry = {
        "retry": retries_used,
        "sent": [name_in_file(t) for t in sent],
        "fixed": [name_in_file(t) for t in sent if t not in still_missing],
        "still_missing": [name_in_file(t) for t in sent if t in still_missing],
    }
    return {"check_report": report, "retries_used": retries_used, "retry_history": [history_entry]}


def name_in_file(triple):
    """('src/click/core.py', 'Context', 'invoke') -> 'core.py Context.invoke', short enough to read in a log."""
    path, name, method = triple
    return f"{os.path.basename(path)} {name}" + (f".{method}" if method else "")


def send_missing_back_or_render(state: RunState):
    """Conditional edge after check: send what is missing back to a worker, up to MAX_RETRIES times."""
    missing = [tuple(t) for t in state["check_report"]["missing"]]
    if not missing:
        return "render_node"
    if state["retries_used"] >= MAX_RETRIES:
        still_missing = ", ".join(name_in_file(t) for t in missing)
        print(f"Gave up after {MAX_RETRIES} retries. Still missing: {still_missing}")
        return "render_node"

    # group by file, then by name with its missing methods; pack the files with the same budget as the first pass
    names_by_file = {}
    for path, name, method in missing:
        methods = names_by_file.setdefault(path, {}).setdefault(name, [])
        if method:
            methods.append(method)
    batches = pack_into_batches(sorted(names_by_file))

    names = ", ".join(name_in_file(t) for t in missing)
    print(f"Retry {state['retries_used'] + 1} of {MAX_RETRIES}: sending {len(missing)} missing names and methods "
          f"in {len(batches)} batch(es) to the retry worker: {names}")
    return [Send("retry_worker_node",
                 {"files": batch, "missing_names_by_file": {path: names_by_file[path] for path in batch}})
            for batch in batches]


def print_check_report(report):
    print(f"\nCheck: {report['documented_count']} of {report['expected_count']} public names and "
          f"{report['documented_methods']} of {report['expected_methods']} methods documented")
    for label in ("missing", "extra", "private", "duplicates"):
        for triple in report[label]:
            print(f"  {label}: {name_in_file(triple)}")
