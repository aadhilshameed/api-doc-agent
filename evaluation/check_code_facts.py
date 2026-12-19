"""Check code_facts.py: does it read the same methods and parameters as pdoc?

No model and no pdoc needed: it reads the saved pdoc baseline. Types are not compared, because pdoc
imports the code and writes full names (click.core.Context) while code_facts.py keeps the text as the
author wrote it (Context). Every difference is printed, so each one can be explained.

    uv run python evaluation/check_code_facts.py --repo C:\\path\\to\\click --package click
"""
import argparse
import json
import os

from api_doc_agent.code_facts import ProjectIndex, read_code_facts
from api_doc_agent.public_names import find_public_names


def module_path(source_folder, module):
    parts = module.split(".")
    as_file = os.path.join(source_folder, *parts) + ".py"
    return as_file if os.path.exists(as_file) else os.path.join(source_folder, *parts, "__init__.py")


def parameter_names(signature):
    """'get_default(\\n ctx: X,\\n call: bool = True\\n) -> Y' -> ['ctx', 'call']"""
    start = signature.find("(")
    if start == -1:
        return None                          # no brackets: pdoc shows no constructor
    depth, piece, pieces = 0, "", []
    for char in signature[start + 1:]:
        if char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                break
            depth -= 1
        if char == "," and depth == 0:
            pieces.append(piece)
            piece = ""
        else:
            piece += char
    pieces.append(piece)
    names = [p.strip().split(":")[0].split("=")[0].strip() for p in pieces]
    return [n for n in names if n and n not in ("/", "*")]


def our_parameter_names(parameters):
    return [p.shown_as for p in parameters]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--package", required=True)
    args = parser.parse_args()

    source = os.path.join(args.repo, "src") if os.path.isdir(os.path.join(args.repo, "src", args.package)) else args.repo
    with open(os.path.join(args.repo, "agent_runs", "pdoc_baseline", "pdoc_baseline.json"), encoding="utf-8") as f:
        baseline = json.load(f)

    all_paths = [os.path.join(folder, name) for folder, _, names in os.walk(os.path.join(source, args.package))
                 for name in names if name.endswith(".py")]
    names_by_file = {}
    for module in baseline["modules"]:
        path = module_path(source, module["module"])
        names_by_file[path] = [n.name for n in find_public_names(path)[0]]
    facts = read_code_facts(names_by_file, all_paths)
    project_classes = {name for classes in ProjectIndex(all_paths).classes.values() for name in classes}

    score = {"methods": [0, 0], "inherited": [0, 0], "parameters": [0, 0]}
    differences = []

    def compare(label, key, theirs, ours):
        score[key][1] += 1
        if theirs == ours:
            score[key][0] += 1
        else:
            differences.append(f"{label}\n      pdoc: {theirs}\n      ours: {ours}")

    for module in baseline["modules"]:
        ours_by_name = facts[module_path(source, module["module"])]
        for item in module["items"]:
            fact = ours_by_name.get(item["name"])
            label = f"{module['module']}.{item['name']}"
            if fact is None:
                differences.append(f"{label}: no fact (pdoc kind {item['kind']})")
                continue
            if item["kind"] in ("function", "class") and fact.kind == item["kind"]:
                compare(f"{label} parameters", "parameters", parameter_names(item["signature"]),
                        our_parameter_names(fact.parameters) if fact.kind == "function" or "(" in fact.signature else None)
            if item["kind"] != "class":
                continue
            ours_methods = {m.name: m for m in fact.methods}
            compare(f"{label} methods", "methods", sorted(m["name"] for m in item["methods"]), sorted(ours_methods))
            for method in item["methods"]:
                if method["name"] in ours_methods:
                    compare(f"{label}.{method['name']} parameters", "parameters",
                            parameter_names(method["signature"]), our_parameter_names(ours_methods[method["name"]].parameters))
            # pdoc also lists methods from dict, Exception and other Python classes, and an inherited
            # __init__; we leave those out (the constructor is already the class's signature)
            theirs_inherited = sorted(entry for entry in item["inherited_methods"]
                                      if entry.split(" (from ")[1][:-1] in project_classes
                                      and not entry.startswith("__init__ "))
            ours_inherited = sorted(f"{m} (from {base})" for base, methods in fact.inherited.items() for m in methods)
            compare(f"{label} inherited", "inherited", theirs_inherited, ours_inherited)

    for key, (same, total) in score.items():
        print(f"{key}: {same} of {total} match")
    print(f"\n{len(differences)} differences:")
    for line in differences:
        print("  " + line)


if __name__ == "__main__":
    main()
