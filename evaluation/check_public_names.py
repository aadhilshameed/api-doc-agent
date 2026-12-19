"""Check public_names.py: does it find the same public names as pdoc?

Two checks, no model and no pdoc needed (it reads the saved pdoc baseline):

1. On a real repo: compare public_names.py with pdoc_baseline.json, module by module.
   Every difference is printed, so each one can be explained.
2. On small made-up modules: the __all__ cases click does not have
   (a plain list, a re-export, a missing name, __all__ built at runtime, TYPE_CHECKING, TypeVar).

    uv run python evaluation/check_public_names.py --repo C:\\path\\to\\click --package click
"""
import argparse
import json
import os
import tempfile
import textwrap

from api_doc_agent.public_names import find_public_names


def module_path(source_folder, module):
    """click.core -> <source>/click/core.py, click -> <source>/click/__init__.py"""
    parts = module.split(".")
    as_file = os.path.join(source_folder, *parts) + ".py"
    return as_file if os.path.exists(as_file) else os.path.join(source_folder, *parts, "__init__.py")


def compare_with_pdoc(repo, package):
    source = os.path.join(repo, "src") if os.path.isdir(os.path.join(repo, "src", package)) else repo
    with open(os.path.join(repo, "agent_runs", "pdoc_baseline", "pdoc_baseline.json"), encoding="utf-8") as f:
        baseline = json.load(f)

    totals = {"same": 0, "only_pdoc": [], "only_ours": [], "kind_differs": []}
    for module in baseline["modules"]:
        theirs = {item["name"]: item["kind"] for item in module["items"]}
        names, notes = find_public_names(module_path(source, module["module"]))
        ours = {n.name: n.kind for n in names}
        for note in notes:
            print(f"note, {module['module']}: {note}")
        for name in sorted(set(theirs) | set(ours)):
            where = f"{module['module']}.{name}"
            if name not in ours:
                totals["only_pdoc"].append(f"{where} ({theirs[name]})")
            elif name not in theirs:
                totals["only_ours"].append(f"{where} ({ours[name]})")
            elif theirs[name] != ours[name]:
                totals["kind_differs"].append(f"{where}: pdoc says {theirs[name]}, ours says {ours[name]}")
            else:
                totals["same"] += 1

    print(f"\n{package}: {totals['same']} names match pdoc exactly (same name, same kind)")
    for label, key in (("Only pdoc has", "only_pdoc"), ("Only ours has", "only_ours"), ("Kind differs", "kind_differs")):
        print(f"{label}: {', '.join(totals[key]) or 'none'}")


def check_all_cases():
    """Each case: a small module and the names it must give."""
    cases = {
        "plain_all.py": ('''
            from .core import Engine
            __all__ = ["start", "Engine", "Missing"]
            def start(): pass
            def stop(): pass
            ''', ["start", "Engine"]),
        "runtime_all.py": ('''
            from . import core
            __all__ = ["start"] + core.__all__
            def start(): pass
            def _hidden(): pass
            ''', ["start"]),
        "plain_rule.py": ('''
            import typing as t
            from os import path
            if t.TYPE_CHECKING:
                from typing import Any
                def only_for_type_checkers(): pass
            T = t.TypeVar("T")
            LIMIT = 10
            class Shape: pass
            def area(): pass
            ''', ["LIMIT", "Shape", "area"]),
        "_private.py": ('''
            def anything(): pass
            ''', []),
    }
    all_passed = True
    with tempfile.TemporaryDirectory() as folder:
        for filename, (code, expected) in cases.items():
            path = os.path.join(folder, filename)
            with open(path, "w", encoding="utf-8") as f:
                f.write(textwrap.dedent(code))
            names, notes = find_public_names(path)
            found = [n.name for n in names]
            passed = sorted(found) == sorted(expected)
            all_passed &= passed
            print(f"{'PASS' if passed else 'FAIL'}  {filename}: found {found}, expected {expected}"
                  + (f"  [{'; '.join(notes)}]" if notes else ""))
    print("All __all__ cases pass." if all_passed else "Some __all__ cases FAILED.")


def main():
    parser = argparse.ArgumentParser(description="Compare public_names.py with pdoc.")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--package", required=True)
    args = parser.parse_args()
    check_all_cases()
    print()
    compare_with_pdoc(args.repo, args.package)


if __name__ == "__main__":
    main()
