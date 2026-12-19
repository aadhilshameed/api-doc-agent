"""public_names: which names in a Python module are public, using pdoc's rules. Code only, no model.

Both agents use this, so they document exactly the same names, and the names pdoc would show:

1. A module whose file name starts with an underscore (_compat.py) is private: nothing in it is public.
   __init__.py is the package itself, so it counts as public.
2. If the module sets __all__ to a plain list or tuple of strings, those names are the public ones,
   whether they are defined in the module or imported into it (a re-export). A name in __all__ that
   does not exist in the module is dropped, with a note.
3. If __all__ is built some other way (added to, or made from other lists), it cannot be read without
   running the code, so the module falls back to rule 4, with a note.
4. Otherwise: every function, class and variable defined at the top of the module whose name does not
   start with an underscore. Imported names do not count, and TypeVars are left out, as pdoc does.

Code inside `if TYPE_CHECKING:` never runs, so names defined only there do not count.
"""
import ast
import os
from dataclasses import dataclass


@dataclass
class PublicName:
    name: str
    kind: str            # "function", "class" or "variable"
    line: int            # where it is defined (or imported) in the file
    imported_from: str = ""   # for a re-export listed in __all__: the module it comes from


def is_private_module(path):
    """_helpers.py is private; __init__.py and __main__.py are not."""
    filename = os.path.basename(path)
    return filename.startswith("_") and not filename.startswith("__")


def is_type_checking_block(node):
    """True for `if TYPE_CHECKING:` and `if typing.TYPE_CHECKING:` (or `t.TYPE_CHECKING`)."""
    test = node.test
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or \
           (isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING")


def is_typevar(value):
    """True for `T = TypeVar("T")` or `T = t.TypeVar("T")`."""
    if not isinstance(value, ast.Call):
        return False
    func = value.func
    name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
    return name == "TypeVar"


def top_level_statements(body):
    """The statements that run when the module is imported, including both sides of an if or try."""
    for node in body:
        if isinstance(node, ast.If):
            if is_type_checking_block(node):
                yield from top_level_statements(node.orelse)   # only the else part runs
            else:
                yield from top_level_statements(node.body)
                yield from top_level_statements(node.orelse)
        elif isinstance(node, ast.Try):
            yield from top_level_statements(node.body)
            for handler in node.handlers:
                yield from top_level_statements(handler.body)
            yield from top_level_statements(node.orelse)
            yield from top_level_statements(node.finalbody)
        else:
            yield node


def definitions(tree):
    """Everything defined or imported at the top of the module: name -> PublicName.

    The first definition wins, so a name defined in both branches of an if counts once.
    """
    defined, imported = {}, {}
    for node in top_level_statements(tree.body):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defined.setdefault(node.name, PublicName(node.name, "function", node.lineno))
        elif isinstance(node, ast.ClassDef):
            defined.setdefault(node.name, PublicName(node.name, "class", node.lineno))
        elif isinstance(node, ast.Assign):
            if is_typevar(node.value):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name):
                    defined.setdefault(target.id, PublicName(target.id, "variable", node.lineno))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            if not is_typevar(node.value):
                defined.setdefault(node.target.id, PublicName(node.target.id, "variable", node.lineno))
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                name = alias.asname or alias.name
                source = "." * node.level + (node.module or "")
                imported.setdefault(name, PublicName(name, "imported", node.lineno, imported_from=source))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                imported.setdefault(name, PublicName(name, "imported", node.lineno, imported_from=alias.name))
    return defined, imported


def read_all(tree):
    """__all__ as a list of names if it is a plain list or tuple of strings, else None.

    Returns (names, note). names is None when there is no __all__ or when it cannot be read
    without running the code; note says which.
    """
    assignments = []
    for node in top_level_statements(tree.body):
        targets = node.targets if isinstance(node, ast.Assign) else \
                  [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign)) else []
        if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
            assignments.append(node)
        # __all__.extend([...]) or __all__.append("x") also change it at runtime
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            func = node.value.func
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "__all__":
                assignments.append(node)

    if not assignments:
        return None, ""
    first = assignments[0]
    is_plain = (len(assignments) == 1 and isinstance(first, (ast.Assign, ast.AnnAssign))
                and isinstance(first.value, (ast.List, ast.Tuple))
                and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in first.value.elts))
    if not is_plain:
        return None, "__all__ is built at runtime, so the naming rule was used instead"
    return [e.value for e in first.value.elts], ""


def find_public_names(path):
    """The public names in one .py file, and notes on anything unusual.

    Returns (names, notes): names is a list of PublicName in file order.
    """
    if is_private_module(path):
        return [], []
    try:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
    except (SyntaxError, UnicodeDecodeError) as error:
        return [], [f"could not parse: {error}"]

    defined, imported = definitions(tree)
    listed, note = read_all(tree)
    notes = [note] if note else []

    if listed is None:
        names = [n for n in defined.values() if not n.name.startswith("_")]
    else:
        names = []
        for name in listed:
            if name in defined:
                names.append(defined[name])
            elif name in imported:
                names.append(imported[name])     # a re-export: documented where it is defined
            else:
                notes.append(f"__all__ lists {name!r}, which does not exist in this module, so it was dropped")
    return sorted(names, key=lambda n: n.line), notes
