"""code_facts: what the code itself says about each public name, read with ast. Code only, no model.

The model writes only the meaning: summaries, what each parameter is for, what is returned and raised.
Everything that can be read straight from the code comes from here, so both agents show the same
signatures, and a signature can never be made up:
- the signature of each function, class (its constructor) and variable
- each parameter's type and default, as written in the code
- the public methods of each class, by pdoc's rule: not starting with an underscore, not __init__,
  not a property (pdoc shows properties as variables)
- the methods a class inherits from other classes in the same project. Methods inherited from
  Python's own classes (dict, Exception) are left out, because they are not this project's API.
"""
import ast
import builtins
import os
from dataclasses import dataclass, field

from api_doc_agent.public_names import is_typevar, top_level_statements

ONE_LINE_LIMIT = 70   # a longer signature is written with one parameter per line, like pdoc does
NO_CONSTRUCTOR_BASES = {"TypedDict", "Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "Protocol", "NamedTuple"}


@dataclass
class ParameterFact:
    name: str        # without * or **, so it matches the name the model writes
    shown_as: str    # with * or ** when it collects extra arguments
    type: str        # the annotation as written in the code, or ""
    default: str     # the default as written in the code, or ""


@dataclass
class MethodFact:
    name: str
    signature: str
    parameters: list[ParameterFact]


@dataclass
class NameFact:
    name: str
    kind: str                                   # "function", "class" or "variable"
    signature: str
    parameters: list[ParameterFact] = field(default_factory=list)   # a class: its constructor's
    methods: list[MethodFact] = field(default_factory=list)         # a class only, in code order
    inherited: dict[str, list[str]] = field(default_factory=dict)   # a class only: base class -> its methods


# ---------- signatures ----------

def parameter_facts(arguments, drop_first):
    """The parameters of a def, in order, with the / and * markers kept for the signature text.

    Returns (facts, parts): facts are the real parameters, parts are the pieces of the signature.
    """
    positional = arguments.posonlyargs + arguments.args
    # defaults belong to the last positional parameters
    defaults = [None] * (len(positional) - len(arguments.defaults)) + list(arguments.defaults)
    facts, parts = [], []

    def add(arg, default, stars=""):
        type_text = ast.unparse(arg.annotation) if arg.annotation is not None else ""
        default_text = ast.unparse(default) if default is not None else ""
        facts.append(ParameterFact(arg.arg, stars + arg.arg, type_text, default_text))
        text = stars + arg.arg
        if type_text:
            text += f": {type_text}"
        if default_text:
            text += f" = {default_text}" if type_text else f"={default_text}"
        parts.append(text)

    for index, (arg, default) in enumerate(zip(positional, defaults)):
        if index == 0 and drop_first:
            continue                      # self or cls is not something a user passes
        add(arg, default)
        if arguments.posonlyargs and arg is arguments.posonlyargs[-1]:
            parts.append("/")
    if arguments.vararg:
        add(arguments.vararg, None, "*")
    elif arguments.kwonlyargs:
        parts.append("*")                 # the parameters after it can only be given by name
    for arg, default in zip(arguments.kwonlyargs, arguments.kw_defaults):
        add(arg, default)
    if arguments.kwarg:
        add(arguments.kwarg, None, "**")
    return facts, parts


def signature_text(name, parts, returns=""):
    tail = f" -> {returns}" if returns else ""
    one_line = f"{name}({', '.join(parts)}){tail}"
    if len(one_line) <= ONE_LINE_LIMIT:
        return one_line
    inner = ",\n".join(f"    {part}" for part in parts)
    return f"{name}(\n{inner}\n){tail}"


def decorator_names(node):
    """@property -> property, @functools.cached_property -> cached_property, @x.setter -> setter"""
    names = []
    for decorator in node.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Name):
            names.append(target.id)
        elif isinstance(target, ast.Attribute):
            names.append(target.attr)
    return names


def function_fact(node, in_class=False):
    decorators = decorator_names(node)
    drop_first = in_class and "staticmethod" not in decorators
    facts, parts = parameter_facts(node.args, drop_first)
    returns = ast.unparse(node.returns) if node.returns is not None else ""
    return node.name, signature_text(node.name, parts, returns), facts


# ---------- classes and methods ----------

def is_property(node):
    return bool({"property", "cached_property", "setter", "getter", "deleter"} & set(decorator_names(node)))


def is_overload(node):
    """An @overload stub only describes one way to call the real function, which comes after it."""
    return "overload" in decorator_names(node)


def class_body_functions(class_node):
    """name -> def, for the functions defined in a class body, leaving out @overload stubs."""
    functions = {}
    for node in class_node.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not is_overload(node):
            functions[node.name] = node
    return functions


def class_body_names(class_node):
    """Every name a class body defines (functions and attributes), so an inherited method it overrides
    is not listed as inherited."""
    names = set(class_body_functions(class_node))
    for node in class_node.body:
        if isinstance(node, ast.Assign):
            names |= {t.id for t in node.targets if isinstance(t, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def is_public_method(node):
    if node.name.startswith("_") or is_property(node):
        return False
    docstring = ast.get_docstring(node) or ""
    return "@private" not in docstring      # pdoc hides anything marked @private


def own_public_methods(class_node):
    return [MethodFact(*function_fact(node, in_class=True))
            for node in class_body_functions(class_node).values() if is_public_method(node)]


# ---------- finding base classes across the project ----------

class ProjectIndex:
    """Every top-level class in the project's files, and what each file imports, so a base class
    written as `Parameter` or `core.Command` can be found in the file that defines it."""

    def __init__(self, paths):
        self.trees = {}
        for path in paths:
            try:
                with open(path, encoding="utf-8") as f:
                    self.trees[path] = ast.parse(f.read())
            except (SyntaxError, UnicodeDecodeError):
                continue
        self.classes = {path: {node.name: node for node in top_level_statements(tree.body)
                               if isinstance(node, ast.ClassDef)}
                        for path, tree in self.trees.items()}
        self.imports = {path: self.read_imports(path, tree) for path, tree in self.trees.items()}

    def read_imports(self, path, tree):
        """name used in the file -> (module path, original name); original name is None for a module."""
        imports = {}
        for node in top_level_statements(tree.body):
            if isinstance(node, ast.ImportFrom):
                module_path = self.module_to_path(path, node.module or "", node.level)
                for alias in node.names:
                    local = alias.asname or alias.name
                    submodule = self.module_to_path(path, ((node.module or "") + "." + alias.name).lstrip("."),
                                                    node.level)
                    if submodule:                                  # from . import core
                        imports[local] = (submodule, None)
                    elif module_path:                              # from .core import Command
                        imports[local] = (module_path, alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    module_path = self.module_to_path(path, alias.name, 0)
                    if module_path and alias.asname:
                        imports[alias.asname] = (module_path, None)
        return imports

    def module_to_path(self, from_path, module, level):
        """.core seen from click/types.py -> click/core.py, if that file is in the project."""
        parts = [p for p in module.split(".") if p]
        if not parts:
            return None
        endings = (os.path.join(*parts) + ".py", os.path.join(*parts, "__init__.py"))
        if level:                              # relative: start from the importing file's folder
            folder = os.path.dirname(from_path)
            for _ in range(level - 1):
                folder = os.path.dirname(folder)
            for ending in endings:
                if os.path.join(folder, ending) in self.trees:
                    return os.path.join(folder, ending)
            return None
        for path in self.trees:                # absolute: click.core is any project file ending in click/core.py
            if any(path.endswith(os.sep + ending) for ending in endings):
                return path
        return None

    def find_class(self, path, expression, depth=0):
        """The (path, ClassDef) a base-class expression points to, or None if it is not in the project."""
        if depth > 10:
            return None
        if isinstance(expression, ast.Subscript):           # Generic[T] or ParamType[t.Any]
            expression = expression.value
        if isinstance(expression, ast.Name):
            name = expression.id
            if name in self.classes.get(path, {}):
                return path, self.classes[path][name]
            if name in self.imports.get(path, {}):
                module_path, original = self.imports[path][name]
                if original:
                    return self.find_class(module_path, ast.Name(original), depth + 1)
            return None
        if isinstance(expression, ast.Attribute) and isinstance(expression.value, ast.Name):   # core.Command
            module_path, original = self.imports.get(path, {}).get(expression.value.id, (None, ""))
            if module_path and original is None:
                return self.find_class(module_path, ast.Name(expression.attr), depth + 1)
        return None

    def ancestors(self, path, class_node):
        """The project classes this class inherits from, nearest first, each once."""
        found, seen = [], set()

        def visit(at_path, node):
            for base in node.bases:
                hit = self.find_class(at_path, base)
                if hit and (hit[0], hit[1].name) not in seen:
                    seen.add((hit[0], hit[1].name))
                    found.append(hit)
                    visit(*hit)

        visit(path, class_node)
        return found

    def base_names(self, path, class_node):
        """The last part of every base name up the chain, to spot TypedDict, Enum and the like."""
        names = set()
        for _, node in [(path, class_node)] + self.ancestors(path, class_node):
            for base in node.bases:
                base = base.value if isinstance(base, ast.Subscript) else base
                names.add(base.id if isinstance(base, ast.Name) else getattr(base, "attr", ""))
        return names


def is_builtin_exception(name):
    value = getattr(builtins, name, None)
    return isinstance(value, type) and issubclass(value, BaseException)


def class_fact(index, path, class_node):
    chain = [(path, class_node)] + index.ancestors(path, class_node)

    # the constructor is the nearest __init__ up the chain
    parameters, parts, has_init = [], [], False
    for _, node in chain:
        init = class_body_functions(node).get("__init__")
        if init is not None:
            parameters, parts = parameter_facts(init.args, drop_first=True)
            has_init = True
            break
    base_names = index.base_names(path, class_node)
    if has_init:
        signature = signature_text(class_node.name, parts)
    elif base_names & NO_CONSTRUCTOR_BASES:
        signature = class_node.name          # a TypedDict or Enum is not called like a normal class
    elif any(is_builtin_exception(name) for name in base_names):
        # an exception with no __init__ of its own takes whatever Python's Exception takes
        parameters = [ParameterFact("args", "*args", "", ""), ParameterFact("kwargs", "**kwargs", "", "")]
        signature = f"{class_node.name}(*args, **kwargs)"
    else:
        signature = f"{class_node.name}()"

    # inherited: public methods of each project ancestor that nothing nearer already defines
    taken = class_body_names(class_node)
    inherited = {}
    for _, node in chain[1:]:
        methods = [m.name for m in own_public_methods(node) if m.name not in taken]
        if methods:
            inherited[node.name] = sorted(methods)
        taken |= class_body_names(node)

    return NameFact(class_node.name, "class", signature, parameters, own_public_methods(class_node), inherited)


def variable_fact(node, name):
    if isinstance(node, ast.AnnAssign):
        return NameFact(name, "variable", f"{name}: {ast.unparse(node.annotation)}")
    return NameFact(name, "variable", name)


def top_level_nodes(tree):
    """name -> the statement that defines it; the first one wins, as in public_names.py."""
    nodes = {}
    for node in top_level_statements(tree.body):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not is_overload(node):        # the real function, not an @overload stub
                nodes.setdefault(node.name, node)
        elif isinstance(node, ast.ClassDef):
            nodes.setdefault(node.name, node)
        elif isinstance(node, ast.Assign) and not is_typevar(node.value):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    nodes.setdefault(target.id, node)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            nodes.setdefault(node.target.id, node)
    return nodes


def read_code_facts(names_by_file, all_paths):
    """names_by_file: path -> the public names to describe. all_paths: every .py file of the project,
    private ones too, because a base class can live in one.

    Returns path -> {name: NameFact}. A re-exported name (defined in another file) gets no fact here.
    """
    index = ProjectIndex(all_paths)
    facts = {}
    for path, names in names_by_file.items():
        tree = index.trees.get(path)
        nodes = top_level_nodes(tree) if tree else {}
        facts[path] = {}
        for name in names:
            node = nodes.get(name)
            if isinstance(node, ast.ClassDef):
                facts[path][name] = class_fact(index, path, node)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _, signature, parameters = function_fact(node)
                facts[path][name] = NameFact(name, "function", signature, parameters)
            elif node is not None:
                facts[path][name] = variable_fact(node, name)
    return facts
