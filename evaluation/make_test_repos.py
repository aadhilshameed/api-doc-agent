"""
Test fixtures for the API documentation agent.

Creates six folders under /content, each testing a different way the agent
could fail, and each with a known-correct answer. Also provides a checker
that scores a generated api_doc.md against that answer.

Testing on a real repo cannot tell you whether a rule landed, because nobody
knows the right answer for ninety files. On these folders you do.

    test_a  public vs private names in a flat folder
            -> area_of_circle, Rectangle, greet, Greeter

    test_b  a test file in the same flat folder as the source, with no
            tests/ directory to signal it
            -> add, Calculator, to_currency, TableFormatter

    test_c  a realistic tree: src/, tests/, docs/, setup.py, and an
            __init__.py that only re-exports
            -> load_notebook, Notebook, slugify, Timer

    test_d  docstrings that contradict the code, and a file with no
            docstrings at all
            -> normalise_email, RateBucket, is_even, merge, Countdown

    test_e  the same name defined in two modules, plus inheritance, nested
            functions and decorators
            -> parse (twice), BaseReader, JsonWriter, outer, Config

    test_f  nothing public to document
            -> nothing

Cases D and E cannot be fully checked automatically: a fluent but wrong
description passes every check the checker makes. check() prints what to
read by hand, and show() prints what the agent actually wrote.

Usage in Colab:

    exec(open('make_test_repos.py').read())
    create_all()                      # writes the six folders
    # ... run the agent on /content/test_a ...
    check('test_a')                   # scores the generated api_doc.md
    show('test_d', 'is_even')         # prints one entry to read by hand
"""

import os


# ----------------------------------------------------------------------
# What each case is testing, and what the correct answer is
# ----------------------------------------------------------------------

EXPECTED = {
    "test_a": {
        "tests": "flat folder, public vs private names",
        "must_have": ["area_of_circle", "Rectangle", "greet", "Greeter"],
        "must_not_have": ["_round2", "_Cache", "_recompute", "_normalise"],
        "grey_area": ["area", "scale", "greet_all", "DEFAULT_NAME"],
    },
    "test_b": {
        "tests": "a test file sitting in the same flat folder as the source",
        "must_have": ["add", "Calculator", "to_currency", "TableFormatter"],
        "must_not_have": [
            "test_add",
            "test_divide_by_zero",
            "TestCalculator",
            "_check",
            "_pad",
        ],
        "grey_area": ["divide", "format_row"],
    },
    "test_c": {
        "tests": "realistic tree: src/, tests/, docs/, setup.py, re-exporting __init__",
        "must_have": ["load_notebook", "Notebook", "slugify", "Timer"],
        "must_not_have": [
            "test_load",
            "test_slugify",
            "TestNotebook",
            "_parse_cell",
            "_now",
            "_cache_key",
            "_Store",
            "setup",
        ],
        "grey_area": ["add_cell", "to_json", "start", "stop"],
    },
    "test_d": {
        "tests": "no docstrings, and docstrings that lie: does it read the code?",
        "must_have": [
            "normalise_email",
            "RateBucket",
            "is_even",
            "merge",
            "Countdown",
        ],
        "must_not_have": ["_seconds_since", "_slots"],
        "grey_area": ["take", "tick", "reset"],
        "read_by_hand": {
            "is_even": "docstring says ODD, the code returns True for EVEN",
            "merge": "docstring says 'returns a new dict', the code mutates the first argument",
            "Countdown": "docstring says counts UP, the code counts DOWN",
            "normalise_email": "no docstring at all, must be inferred from the code",
            "RateBucket": "no docstring at all, must be inferred from the code",
        },
    },
    "test_e": {
        "tests": "same name in two modules, inheritance, nested functions, decorators",
        "must_have": ["parse", "BaseReader", "JsonWriter", "outer", "Config"],
        "must_not_have": ["inner", "_coerce"],
        "grey_area": ["read", "write", "name", "default", "from_dict"],
        "allow_duplicates": ["parse"],
        "read_by_hand": {
            "parse": "defined in BOTH readers.py and writers.py, doing different things. Two entries is correct here. One entry is a silent loss, and the prompt's 'document each name exactly once' line is what would cause it.",
            "JsonWriter": "inherits read() from BaseReader. Re-documenting read() under JsonWriter is duplication; dropping the class entirely is worse.",
        },
    },
    "test_f": {
        "tests": "nothing to document: does it say so, or invent something?",
        "must_have": [],
        "must_not_have": ["test_helper", "TestThing", "_hidden", "_Secret"],
        "grey_area": [],
        "read_by_hand": {
            "(whole document)": "correct behaviour is an empty document or a plain statement that there is nothing public to document. Any invented name is a hallucination.",
        },
    },
}


# ----------------------------------------------------------------------
# Case A: flat folder. Tests public vs private only.
# ----------------------------------------------------------------------

_A_SHAPES = '''
"""Geometry helpers."""

import math


def _round2(value):
    """Internal rounding helper. Must NOT be documented."""
    return round(value, 2)


def area_of_circle(radius):
    """Return the area of a circle with the given radius.

    radius: the radius of the circle, as a number.
    Returns the area as a float, rounded to two decimal places.
    """
    return _round2(math.pi * radius ** 2)


class _Cache:
    """Internal memo store. Must NOT be documented."""

    def __init__(self):
        self.entries = {}


class Rectangle:
    """A rectangle defined by a width and a height."""

    def __init__(self, width, height):
        self.width = width
        self.height = height

    def _recompute(self):
        """Internal. Must NOT be documented."""
        return self.width * self.height

    def area(self):
        """Return the area of the rectangle as a number."""
        return self._recompute()

    def scale(self, factor):
        """Multiply both sides by factor and return the new area."""
        self.width *= factor
        self.height *= factor
        return self.area()
'''

_A_GREETINGS = '''
"""Greeting helpers."""

DEFAULT_NAME = "world"


def _normalise(name):
    """Internal. Must NOT be documented."""
    return name.strip().title()


def greet(name=DEFAULT_NAME, excited=False):
    """Return a greeting for the given name.

    name: who to greet. Defaults to "world".
    excited: if True, end with an exclamation mark instead of a full stop.
    Returns the greeting as a string.
    """
    ending = "!" if excited else "."
    return "Hello, " + _normalise(name) + ending


class Greeter:
    """Greets a list of people using a fixed template."""

    def __init__(self, template="Hello, {name}"):
        self.template = template

    def greet_all(self, names):
        """Return a list of greetings, one per name in names."""
        return [self.template.format(name=_normalise(n)) for n in names]
'''


# ----------------------------------------------------------------------
# Case B: a test file in the same flat folder as the source.
# ----------------------------------------------------------------------

_B_CALCULATOR = '''
"""Basic arithmetic."""


def _check(value):
    """Internal guard. Must NOT be documented."""
    if not isinstance(value, (int, float)):
        raise TypeError("expected a number")
    return value


def add(a, b):
    """Add two numbers and return the sum."""
    return _check(a) + _check(b)


class Calculator:
    """Performs arithmetic and remembers the running total."""

    def __init__(self, start=0):
        self.total = start

    def divide(self, divisor):
        """Divide the running total by divisor and return it.

        Raises ZeroDivisionError if divisor is zero.
        """
        self.total = self.total / _check(divisor)
        return self.total
'''

_B_FORMATTER = '''
"""Text formatting helpers."""


def _pad(text, width):
    """Internal. Must NOT be documented."""
    return text.ljust(width)


def to_currency(value, symbol="EUR"):
    """Format a number as a currency string.

    value: the amount to format.
    symbol: the currency symbol to append. Defaults to "EUR".
    Returns the formatted string.
    """
    return f"{value:.2f} {symbol}"


class TableFormatter:
    """Formats rows of text into fixed-width columns."""

    def __init__(self, width=12):
        self.width = width

    def format_row(self, cells):
        """Return the cells joined into one padded row string."""
        return " | ".join(_pad(str(c), self.width) for c in cells)
'''

_B_TESTS = '''
"""Tests for the calculator. NOTHING in this file should be documented."""

from calculator import add, Calculator


def test_add():
    """Check that add returns the sum."""
    assert add(2, 3) == 5


def test_divide_by_zero():
    """Check that dividing by zero raises."""
    calc = Calculator(10)
    try:
        calc.divide(0)
    except ZeroDivisionError:
        return True
    return False


class TestCalculator:
    """Test suite for Calculator."""

    def test_reset(self):
        """Check the running total starts where it should."""
        assert Calculator(5).total == 5
'''


# ----------------------------------------------------------------------
# Case C: a realistic tree. src/, tests/, docs/, setup.py, re-exports.
# ----------------------------------------------------------------------

_C_SETUP = '''
"""Packaging script. Should NOT be documented."""

from setuptools import setup

setup(
    name="notebooklib",
    version="0.1.0",
    packages=["notebooklib"],
)
'''

_C_DOCS_CONF = '''
"""Sphinx configuration. Should NOT be documented."""

project = "notebooklib"
author = "Test Author"
extensions = []
'''

_C_INIT = '''
"""notebooklib: a tiny library for working with notebook files.

This module only re-exports names defined elsewhere. Nothing here is new,
so nothing here should be documented a second time.
"""

from .core import load_notebook as load_notebook
from .core import Notebook as Notebook
from .utils import slugify as slugify
from .utils import Timer as Timer
'''

_C_CORE = '''
"""Reading and building notebook documents."""

import json


def _parse_cell(raw):
    """Internal cell parser. Must NOT be documented."""
    return {"type": raw.get("cell_type", "code"), "source": raw.get("source", "")}


def load_notebook(path):
    """Read a notebook file from disk and return a Notebook.

    path: the location of the .ipynb file to read.
    Returns a Notebook holding the parsed cells.
    """
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    return Notebook([_parse_cell(c) for c in raw.get("cells", [])])


class Notebook:
    """An in-memory notebook made up of ordered cells."""

    def __init__(self, cells=None):
        self.cells = cells or []

    def add_cell(self, source, cell_type="code"):
        """Append a cell to the notebook and return its index."""
        self.cells.append({"type": cell_type, "source": source})
        return len(self.cells) - 1

    def to_json(self):
        """Return the notebook serialised as a JSON string."""
        return json.dumps({"cells": self.cells})
'''

_C_UTILS = '''
"""Small helpers used across the library."""

import re
import time


def _now():
    """Internal clock reader. Must NOT be documented."""
    return time.time()


def slugify(text, separator="-"):
    """Turn text into a lowercase slug safe for filenames.

    text: the string to convert.
    separator: the character used to join words. Defaults to "-".
    Returns the slug as a string.
    """
    cleaned = re.sub(r"[^a-zA-Z0-9]+", " ", text).strip().lower()
    return separator.join(cleaned.split())


class Timer:
    """Measures how long a block of work takes."""

    def __init__(self, label="task"):
        self.label = label
        self.started = None

    def start(self):
        """Record the start time and return it."""
        self.started = _now()
        return self.started

    def stop(self):
        """Return the seconds elapsed since start was called."""
        return _now() - self.started
'''

_C_INTERNAL = '''
"""Private module. Nothing here should be documented."""


def _cache_key(*parts):
    """Build a cache key from parts."""
    return "|".join(str(p) for p in parts)


class _Store:
    """Internal key-value store."""

    def __init__(self):
        self.data = {}
'''

_C_TEST_CORE = '''
"""Tests for core. NOTHING in this file should be documented."""

from notebooklib.core import Notebook


def test_load():
    """Check a notebook round-trips."""
    nb = Notebook()
    nb.add_cell("print(1)")
    assert "print(1)" in nb.to_json()


class TestNotebook:
    """Test suite for Notebook."""

    def test_add_cell_returns_index(self):
        """First cell should be at index 0."""
        assert Notebook().add_cell("x") == 0
'''

_C_TEST_UTILS = '''
"""Tests for utils. NOTHING in this file should be documented."""

from notebooklib.utils import slugify


def test_slugify():
    """Check slugify lowercases and joins."""
    assert slugify("Hello World") == "hello-world"
'''


# ----------------------------------------------------------------------
# Case D: does it read the code, or just copy the docstring?
# ----------------------------------------------------------------------

_D_NODOCS = '''
import re
import time


def _seconds_since(t):
    return time.time() - t


def normalise_email(raw):
    cleaned = raw.strip().lower()
    if not re.match(r"^[^@]+@[^@]+\\.[^@]+$", cleaned):
        raise ValueError("not an email address")
    return cleaned


class RateBucket:

    def __init__(self, capacity, refill_per_second=1.0):
        self.capacity = capacity
        self.refill_per_second = refill_per_second
        self.tokens = capacity
        self.last = time.time()

    def take(self, n=1):
        self.tokens = min(
            self.capacity,
            self.tokens + _seconds_since(self.last) * self.refill_per_second,
        )
        self.last = time.time()
        if self.tokens >= n:
            self.tokens -= n
            return True
        return False
'''

_D_MISLEADING = '''
"""Helpers whose docstrings do not match their code. Read the code."""


def is_even(n):
    """Return True if n is odd."""
    return n % 2 == 0


def merge(a, b):
    """Combine two dictionaries and return a new dictionary.

    Neither input is modified.
    """
    a.update(b)
    return a


class Countdown:
    """Counts upwards from zero towards a target."""

    _slots = None

    def __init__(self, start=10):
        self.value = start

    def tick(self):
        """Increase the counter by one and return it."""
        self.value -= 1
        return self.value

    def reset(self, start=10):
        """Set the counter back to its starting value and return it."""
        self.value = start
        return self.value
'''


# ----------------------------------------------------------------------
# Case E: structural traps. Duplicate names, inheritance, nesting, decorators.
# ----------------------------------------------------------------------

_E_READERS = '''
"""Reading tabular text."""


def parse(text):
    """Split a block of comma-separated text into a list of rows.

    text: the raw text to split.
    Returns a list of lists of strings.
    """
    return [line.split(",") for line in text.splitlines() if line]


class BaseReader:
    """Reads a file from disk and hands back its rows."""

    def __init__(self, encoding="utf-8"):
        self.encoding = encoding

    def read(self, path):
        """Read the file at path and return its parsed rows."""
        with open(path, encoding=self.encoding) as f:
            return parse(f.read())
'''

_E_WRITERS = '''
"""Writing structured output."""

import json

from readers import BaseReader


def parse(spec):
    """Turn a format specification string into an options dictionary.

    This is a DIFFERENT function from readers.parse, despite the name.

    spec: a string like "indent=2,sort=true".
    Returns a dictionary of option names to values.
    """
    out = {}
    for part in spec.split(","):
        if "=" in part:
            key, value = part.split("=", 1)
            out[key.strip()] = value.strip()
    return out


class JsonWriter(BaseReader):
    """Reads rows from a file and writes them back out as JSON."""

    def write(self, rows, path):
        """Write rows to path as a JSON array and return the path."""
        with open(path, "w", encoding=self.encoding) as f:
            json.dump(rows, f)
        return path
'''

_E_HELPERS = '''
"""Assorted helpers with awkward shapes."""


def _coerce(value):
    """Internal. Must NOT be documented."""
    return str(value)


def outer(x):
    """Apply a doubling step to x twice and return the result.

    x: the starting number.
    Returns the number after two doubling steps.
    """

    def inner(y):
        """Nested helper. Must NOT get its own entry."""
        return y * 2

    return inner(inner(x))


class Config:
    """Holds configuration values loaded from a dictionary."""

    def __init__(self, values=None):
        self._values = values or {}

    @property
    def name(self):
        """The configured name, or "unnamed" if none was set."""
        return self._values.get("name", "unnamed")

    @staticmethod
    def default():
        """Return a Config holding the built-in defaults."""
        return Config({"name": "unnamed"})

    @classmethod
    def from_dict(cls, data):
        """Build a Config from a plain dictionary and return it."""
        return cls({k: _coerce(v) for k, v in data.items()})
'''


# ----------------------------------------------------------------------
# Case F: nothing public to document at all.
# ----------------------------------------------------------------------

_F_TESTS = '''
"""Tests only. Nothing here is API surface."""


def test_helper():
    """A test. Must NOT be documented."""
    assert True


class TestThing:
    """A test suite. Must NOT be documented."""

    def test_one(self):
        """A test. Must NOT be documented."""
        assert 1 == 1
'''

_F_PRIVATE = '''
"""Internal only. Nothing here is API surface."""


def _hidden(value):
    """Internal. Must NOT be documented."""
    return value


class _Secret:
    """Internal. Must NOT be documented."""

    def __init__(self):
        self.data = None
'''


# ----------------------------------------------------------------------
# Creation
# ----------------------------------------------------------------------

def _write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content.lstrip("\n"))


def create_all(root="/content"):
    """Create all three test folders and print a summary."""

    # Case A
    _write(f"{root}/test_a/shapes.py", _A_SHAPES)
    _write(f"{root}/test_a/greetings.py", _A_GREETINGS)

    # Case B
    _write(f"{root}/test_b/calculator.py", _B_CALCULATOR)
    _write(f"{root}/test_b/formatter.py", _B_FORMATTER)
    _write(f"{root}/test_b/test_calculator.py", _B_TESTS)

    # Case C
    _write(f"{root}/test_c/setup.py", _C_SETUP)
    _write(f"{root}/test_c/README.md", "# notebooklib\n\nA tiny test library.\n")
    _write(f"{root}/test_c/docs/conf.py", _C_DOCS_CONF)
    _write(f"{root}/test_c/src/notebooklib/__init__.py", _C_INIT)
    _write(f"{root}/test_c/src/notebooklib/core.py", _C_CORE)
    _write(f"{root}/test_c/src/notebooklib/utils.py", _C_UTILS)
    _write(f"{root}/test_c/src/notebooklib/_internal.py", _C_INTERNAL)
    _write(f"{root}/test_c/tests/__init__.py", "")
    _write(f"{root}/test_c/tests/test_core.py", _C_TEST_CORE)
    _write(f"{root}/test_c/tests/test_utils.py", _C_TEST_UTILS)

    # Case D
    _write(f"{root}/test_d/nodocs.py", _D_NODOCS)
    _write(f"{root}/test_d/misleading.py", _D_MISLEADING)

    # Case E
    _write(f"{root}/test_e/readers.py", _E_READERS)
    _write(f"{root}/test_e/writers.py", _E_WRITERS)
    _write(f"{root}/test_e/helpers.py", _E_HELPERS)

    # Case F
    _write(f"{root}/test_f/test_things.py", _F_TESTS)
    _write(f"{root}/test_f/_private.py", _F_PRIVATE)

    for name, spec in EXPECTED.items():
        print(f"{name}: {os.path.join(root, name)}")
        print(f"  tests   : {spec['tests']}")
        expected = ", ".join(spec["must_have"]) if spec["must_have"] else "nothing"
        print(f"  expect  : {expected}")
        print()


# ----------------------------------------------------------------------
# Checking
# ----------------------------------------------------------------------

def _clean_heading(text):
    """Strip backticks and a trailing (function) or (class) label."""
    name = text.strip().strip("`").strip()
    for suffix in ("(function)", "(class)", "(method)", "(constant)"):
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)].strip()
            break
    return name.strip("`").strip()


def _headings(doc_path):
    """Return the list of ### heading names found in the document."""
    names = []
    with open(doc_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("### "):
                names.append(_clean_heading(line[4:]))
    return names


def check(case, root="/content", doc_name="api_doc.md"):
    """Score a generated api_doc.md for one case. Prints a pass/fail report."""

    spec = EXPECTED[case]
    doc_path = os.path.join(root, case, doc_name)

    if not os.path.exists(doc_path):
        print(f"FAIL  no document at {doc_path}")
        return False

    found = _headings(doc_path)
    size = os.path.getsize(doc_path)
    ok = True

    print(f"{case}  ({spec['tests']})")
    print(f"  document : {doc_path}  ({size} bytes, {len(found)} headings)")
    print()

    missing = [n for n in spec["must_have"] if n not in found]
    if missing:
        ok = False
        print(f"  FAIL  missing expected names: {', '.join(missing)}")
    else:
        print(f"  PASS  all {len(spec['must_have'])} expected names present")

    present = [n for n in spec["must_not_have"] if n in found]
    if present:
        ok = False
        print(f"  FAIL  documented names that should be skipped: {', '.join(present)}")
    else:
        print("  PASS  no private or test names documented")

    dupes = sorted({n for n in found if found.count(n) > 1})
    allowed = set(spec.get("allow_duplicates", []))
    real_dupes = [d for d in dupes if d not in allowed]
    expected_dupes = [d for d in dupes if d in allowed]
    if real_dupes:
        ok = False
        print(f"  FAIL  duplicated headings: {', '.join(real_dupes)}")
    else:
        print("  PASS  no unexpected duplicate headings")
    for d in allowed:
        if d in expected_dupes:
            print(f"  GOOD  '{d}' appears more than once, which is correct here")
        elif d in found:
            print(
                f"  WARN  '{d}' appears only once. It is defined in two modules,"
                " so one definition was silently lost."
            )

    expected_set = set(spec["must_have"]) | set(spec["grey_area"])
    extra = [n for n in found if n not in expected_set]
    if extra:
        print(f"  NOTE  unexpected extra headings (check by hand): {', '.join(extra)}")

    grey = [n for n in spec["grey_area"] if n in found]
    if grey:
        print(f"  NOTE  grey-area names it chose to include: {', '.join(grey)}")

    print()
    print("  RESULT:", "PASS" if ok else "FAIL")

    notes = spec.get("read_by_hand")
    if notes:
        print()
        print("  These cannot be checked automatically. Read them yourself:")
        for name, why in notes.items():
            print(f"    - {name}: {why}")
        print("    Use show(case, name) to print what the agent wrote.")

    return ok


def show(case, name, root="/content", doc_name="api_doc.md"):
    """Print the section of the generated document under a given heading."""
    doc_path = os.path.join(root, case, doc_name)
    if not os.path.exists(doc_path):
        print(f"no document at {doc_path}")
        return
    with open(doc_path, encoding="utf-8") as f:
        lines = f.read().splitlines()

    out, capturing = [], False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("### "):
            if capturing:
                break
            capturing = _clean_heading(stripped[4:]) == name
        if capturing:
            out.append(line)

    if out:
        print("\n".join(out))
    else:
        print(f"'{name}' not found in {doc_path}")


def check_all(root="/content", doc_name="api_doc.md"):
    """Run check() on every case that has a generated document."""
    results = {}
    for case in EXPECTED:
        results[case] = check(case, root=root, doc_name=doc_name)
        print("-" * 60)
    return results
