"""pdoc baseline: what pdoc, a standard documentation tool, documents for a repo.

pdoc builds API docs from the docstrings the authors wrote. This script runs
pdoc's own Python API (not its HTML output) on a package and saves every public
module, function, class, method and variable with its signature and docstring.
The result is the reference the agents are compared against.

Run it in a throwaway environment, so pdoc and the target's dependencies never
enter the project's .venv (pdoc has to import the package to read it):

    uv run --no-project --python 3.14 --with pdoc==16.0.0 python evaluation/pdoc_baseline.py --repo C:\\path\\to\\click --package click

For a repo with dependencies, add them with more --with flags (e.g. --with httpcore).

Writes two files to <repo>/agent_runs/pdoc_baseline/ (or --out):
    pdoc_baseline.json   every public item, for the scoring scripts
    pdoc_baseline.md     the same, readable in VS Code
"""
import argparse
import json
import os
import sys
import types
import warnings
from datetime import datetime

import pdoc
import pdoc.doc as doc
from pdoc import extract
from pdoc.render import env


def find_source_folder(repo, package):
    """The folder that contains the package: <repo>/src for a src layout, otherwise <repo>."""
    if os.path.isdir(os.path.join(repo, "src", package)):
        return os.path.join(repo, "src")
    return repo


def pdoc_is_public(all_modules):
    """pdoc's own public test, the one its HTML pages use.

    pdoc keeps this rule in its page template, not in its Python API, so this borrows it the
    same way pdoc's search index does: render the template once and take is_public from it.
    Tied to pdoc 16.0.0, which is why the run command pins that version.
    """
    template = env.get_template("module.html.jinja2")
    context = template.new_context({"module": doc.Module(types.ModuleType("")), "all_modules": all_modules})
    for _ in template.root_render_func(context):
        pass
    return lambda item: bool(context["is_public"](item).strip())


def signature_text(function, in_class=False):
    """pdoc shows self (or cls) in a method's signature; it is left out here, as the agents leave it out.
    A plain function or a static method keeps its first parameter."""
    try:
        drop_self = in_class and not function.is_staticmethod
        signature = function.signature_without_self if drop_self else function.signature
        return f"{function.name}{signature}"
    except Exception:
        return function.name


def describe_function(function, is_public, in_class=False):
    return {
        "name": function.name,
        "kind": "function",
        "signature": signature_text(function, in_class),
        "docstring": function.docstring.strip(),
        "has_docstring": bool(function.docstring.strip()),
    }


def describe_class(cls, is_public):
    constructor = cls.members.get("__init__")
    methods = [describe_function(m, is_public, in_class=True) for m in cls.own_members
               if isinstance(m, doc.Function) and m.name != "__init__" and is_public(m)]
    inherited = sorted({f"{m.name} (from {defined_in[1]})"
                        for defined_in, members in cls.inherited_members.items()
                        for m in members if isinstance(m, doc.Function) and is_public(m)})
    return {
        "name": cls.name,
        "kind": "class",
        "signature": f"{cls.name}{constructor.signature_without_self}" if isinstance(constructor, doc.Function) else cls.name,
        "docstring": cls.docstring.strip(),
        "has_docstring": bool(cls.docstring.strip()),
        "methods": methods,
        "inherited_methods": inherited,
    }


def describe_variable(variable):
    return {
        "name": variable.name,
        "kind": "variable",
        "signature": f"{variable.name}{variable.annotation_str}",
        "docstring": variable.docstring.strip(),
        "has_docstring": bool(variable.docstring.strip()),
    }


def build_baseline(repo, package, exclude):
    sys.path.insert(0, find_source_folder(repo, package))   # the repo's code wins over any installed copy
    specs = [package] + [f"!{pattern}" for pattern in exclude]

    all_modules, skipped = {}, []
    for name in extract.walk_specs(specs):
        try:
            all_modules[name] = doc.Module.from_name(name)
        except Exception as error:                            # e.g. a Windows-only module on Linux
            skipped.append({"module": name, "reason": f"{type(error).__name__}: {error}"})

    is_public = pdoc_is_public(all_modules)
    modules = []
    for name, module in all_modules.items():
        if name != package and not is_public(module):         # pdoc hides private modules such as _compat
            continue
        items = []
        for member in module.members.values():
            if not is_public(member):
                continue
            if isinstance(member, doc.Class):
                items.append(describe_class(member, is_public))
            elif isinstance(member, doc.Function):
                items.append(describe_function(member, is_public))
            elif isinstance(member, doc.Variable):
                items.append(describe_variable(member))
        modules.append({"module": name, "docstring": module.docstring.strip(), "items": items})

    return {
        "tool": "pdoc",
        "pdoc_version": pdoc.__version__,
        "python_version": sys.version.split()[0],
        "repo": repo,
        "package": package,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "skipped_modules": skipped,
        "counts": count(modules),
        "modules": modules,
    }


def count(modules):
    items = [item for module in modules for item in module["items"]]
    methods = [m for item in items for m in item.get("methods", [])]
    counts = {"modules": len(modules)}
    for kind, plural in (("function", "functions"), ("class", "classes"), ("variable", "variables")):
        of_kind = [item for item in items if item["kind"] == kind]
        counts[plural] = len(of_kind)
        counts[plural + "_without_docstring"] = sum(not item["has_docstring"] for item in of_kind)
    counts["methods"] = len(methods)
    counts["methods_without_docstring"] = sum(not m["has_docstring"] for m in methods)
    return counts


def to_markdown(baseline):
    c = baseline["counts"]
    lines = [
        f"# pdoc baseline: {baseline['package']}",
        "",
        f"pdoc {baseline['pdoc_version']}, Python {baseline['python_version']}, {baseline['generated_at']}",
        "",
        "| What | Count | Without a docstring |",
        "| --- | --- | --- |",
        f"| Modules | {c['modules']} | |",
        f"| Functions | {c['functions']} | {c['functions_without_docstring']} |",
        f"| Classes | {c['classes']} | {c['classes_without_docstring']} |",
        f"| Variables | {c['variables']} | {c['variables_without_docstring']} |",
        f"| Methods | {c['methods']} | {c['methods_without_docstring']} |",
        "",
    ]
    if baseline["skipped_modules"]:
        lines += ["Modules pdoc could not import (left out):", ""]
        lines += [f"- `{s['module']}`: {s['reason']}" for s in baseline["skipped_modules"]]
        lines.append("")
    for module in baseline["modules"]:
        lines += [f"## {module['module']}", ""]
        for item in module["items"]:
            lines += [f"### {item['name']} ({item['kind']})", "", "```python", item["signature"], "```", ""]
            lines += [item["docstring"] or "*No docstring*", ""]
            for method in item.get("methods", []):
                lines += [f"#### {method['name']}", "", "```python", method["signature"], "```", ""]
                lines += [method["docstring"] or "*No docstring*", ""]
            if item.get("inherited_methods"):
                lines += ["Inherited: " + ", ".join(f"`{m}`" for m in item["inherited_methods"]), ""]
            lines += ["---", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Save what pdoc documents for a repo.")
    parser.add_argument("--repo", required=True, help="the repo folder, e.g. C:\\...\\test-repos\\click")
    parser.add_argument("--package", required=True, help="the import name, e.g. click")
    parser.add_argument("--exclude", nargs="*", default=[], help="modules to leave out, e.g. invoke.vendor")
    parser.add_argument("--out", help="output folder (default: <repo>/agent_runs/pdoc_baseline)")
    args = parser.parse_args()

    warnings.filterwarnings("ignore")                         # pdoc warns about every odd docstring
    baseline = build_baseline(os.path.abspath(args.repo), args.package, args.exclude)

    out = args.out or os.path.join(args.repo, "agent_runs", "pdoc_baseline")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "pdoc_baseline.json"), "w", encoding="utf-8") as f:
        json.dump(baseline, f, indent=2, ensure_ascii=False)
    with open(os.path.join(out, "pdoc_baseline.md"), "w", encoding="utf-8") as f:
        f.write(to_markdown(baseline))

    c = baseline["counts"]
    print(f"{c['modules']} modules, {c['functions']} functions, {c['classes']} classes, "
          f"{c['variables']} variables, {c['methods']} methods")
    print(f"Without a docstring: {c['functions_without_docstring']} functions, {c['classes_without_docstring']} classes, "
          f"{c['variables_without_docstring']} variables, {c['methods_without_docstring']} methods")
    if baseline["skipped_modules"]:
        print("Could not import:", ", ".join(s["module"] for s in baseline["skipped_modules"]))
    print("Written to", out)


if __name__ == "__main__":
    main()
