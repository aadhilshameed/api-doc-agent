"""scan: find the .py files worth looking at, with the public names in each (pdoc's rules). Code only, no model."""
import os

from api_doc_agent.code_facts import read_code_facts
from api_doc_agent.orchestrated.state import RunState
from api_doc_agent.public_names import find_public_names

SKIP_FOLDERS = {"node_modules", "build", "dist", "docs", "examples", "example",
                "demo", "samples", "benchmarks", "tests", "test"}
TOOLING_FILES = {"setup.py", "conf.py", "noxfile.py", "conftest.py"}


def is_test_file(filename):
    return filename.startswith("test_") or filename.endswith("_test.py")


def scan_repo(root):
    files = []
    all_paths = []     # every .py file, private ones too, because a base class can live in one
    for dirpath, dirnames, filenames in os.walk(root):
        # editing dirnames in place stops os.walk from going into these folders
        dirnames[:] = [
            d for d in dirnames
            if not d.startswith(".")
            and d not in SKIP_FOLDERS
            and not os.path.exists(os.path.join(dirpath, d, "pyvenv.cfg"))
        ]
        for filename in filenames:
            if not filename.endswith(".py"):
                continue
            all_paths.append(os.path.join(dirpath, filename))
            if is_test_file(filename) or filename in TOOLING_FILES:
                continue
            path = os.path.join(dirpath, filename)
            # pdoc's rules, shared with the single agent; a private file (_compat.py) gives no names
            names, notes = find_public_names(path)
            for note in notes:
                print(f"{os.path.basename(path)}: {note}")
            if names:               # no public names means nothing to document
                files.append({"path": path, "public_names": [n.name for n in names]})

    # what code can say for sure: signatures, the methods of each class, inherited methods
    facts = read_code_facts({file["path"]: file["public_names"] for file in files}, all_paths)
    for file in files:
        file["facts"] = facts[file["path"]]
    return files


def scan_node(state: RunState):
    return {"files": scan_repo(state["root"])}
