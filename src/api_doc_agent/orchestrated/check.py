"""check: compare what the workers documented with the public names in the files Terra kept. Code only, no model."""
import os
from collections import Counter

from langgraph.types import Send

from api_doc_agent.orchestrated.batch import pack_into_batches
from api_doc_agent.orchestrated.state import RunState

MAX_RETRIES = 2    # how many times missing names are sent back to a worker before giving up


def check_node(state: RunState):
    # every (file, name) pair scan found in the files Terra kept
    expected = {(file["path"], name)
                for file in state["kept_files"]
                for name in file["public_names"]}

    # every (file, name) pair the workers documented
    documented = [(item.file, item.name)
                  for worker_output in state["results"]
                  for item in worker_output.documented_items]
    counts = Counter(documented)
    documented_set = set(documented)

    report = {
        "expected_count": len(expected),
        "documented_count": len(documented_set & expected),
        "missing": sorted(expected - documented_set),       # scan found it, no worker documented it
        "extra": sorted(documented_set - expected),         # documented, but scan never listed it
        "private": sorted(p for p in documented_set if p[1].startswith("_")),
        "duplicates": sorted(p for p, n in counts.items() if n > 1),
    }
    # the first check has no report before it; every later check comes right after a retry
    if "check_report" not in state:
        return {"check_report": report, "retries_used": 0}

    retries_used = state["retries_used"] + 1
    sent = [tuple(pair) for pair in state["check_report"]["missing"]]   # what the retry was asked for
    still_missing = set(report["missing"])
    history_entry = {
        "retry": retries_used,
        "sent": [name_in_file(pair) for pair in sent],
        "fixed": [name_in_file(pair) for pair in sent if pair not in still_missing],
        "still_missing": [name_in_file(pair) for pair in sent if pair in still_missing],
    }
    return {"check_report": report, "retries_used": retries_used, "retry_history": [history_entry]}


def name_in_file(pair):
    """('src/click/termui.py', 'prompt') -> 'termui.py prompt', short enough to read in a log."""
    path, name = pair
    return f"{os.path.basename(path)} {name}"


def send_missing_back_or_render(state: RunState):
    """Conditional edge after check: send what is missing back to a worker, up to MAX_RETRIES times."""
    missing = state["check_report"]["missing"]
    if not missing:
        return "render_node"
    if state["retries_used"] >= MAX_RETRIES:
        still_missing = ", ".join(name_in_file(pair) for pair in missing)
        print(f"Gave up after {MAX_RETRIES} retries. Still missing: {still_missing}")
        return "render_node"

    # group the missing names by file, then pack those files with the same budget as the first pass
    names_by_file = {}
    for path, name in missing:
        names_by_file.setdefault(path, []).append(name)
    batches = pack_into_batches(sorted(names_by_file))

    names = ", ".join(name_in_file(pair) for pair in missing)
    print(f"Retry {state['retries_used'] + 1} of {MAX_RETRIES}: sending {len(missing)} missing names "
          f"in {len(batches)} batch(es) to the retry worker: {names}")
    return [Send("retry_worker_node",
                 {"files": batch, "missing_names_by_file": {path: names_by_file[path] for path in batch}})
            for batch in batches]


def print_check_report(report):
    print(f"\nCheck: {report['documented_count']} of {report['expected_count']} public names documented")
    for label in ("missing", "extra", "private", "duplicates"):
        for path, name in report[label]:
            print(f"  {label}: {os.path.basename(path)} {name}")
