"""scan: find the .py files worth looking at, with the public names in each. Code only, no model."""
import ast
import os

from api_doc_agent.orchestrated.state import RunState

SKIP_FOLDERS = {"node_modules", "build", "dist", "docs", "examples", "example",
                "demo", "samples", "benchmarks", "tests", "test"}
TOOLING_FILES = {"setup.py", "conf.py", "noxfile.py", "conftest.py"}


def is_test_file(filename):
    return filename.startswith("test_") or filename.endswith("_test.py")


def is_private_file(filename):
    # _helpers.py is private, but __init__.py and __main__.py are not
    return filename.startswith("_") and not filename.startswith("__")


def public_names(path):
    """Names of public functions and classes defined at the top of a file."""
    try:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
    except (SyntaxError, UnicodeDecodeError) as e:
        print(f"Could not parse {path}: {e}")
        return []

    names = []
    for node in tree.body:          # tree.body is only the top level, not inside functions
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_") and node.name != "main":
                names.append(node.name)
    return names


def scan_repo(root):
    files = []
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
            if is_test_file(filename) or is_private_file(filename) or filename in TOOLING_FILES:
                continue
            path = os.path.join(dirpath, filename)
            names = public_names(path)
            if names:               # no public names means nothing to document
                files.append({"path": path, "public_names": names})
    return files


def scan_node(state: RunState):
    return {"files": scan_repo(state["root"])}
