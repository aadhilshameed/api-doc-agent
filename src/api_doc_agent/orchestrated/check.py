"""check: compare what the workers documented with what scan found. Code only, no model."""
import os
from collections import Counter

from api_doc_agent.orchestrated.state import RunState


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
    return {"check_report": report}


def print_check_report(report):
    print(f"\nCheck: {report['documented_count']} of {report['expected_count']} public names documented")
    for label in ("missing", "extra", "private", "duplicates"):
        for path, name in report[label]:
            print(f"  {label}: {os.path.basename(path)} {name}")
