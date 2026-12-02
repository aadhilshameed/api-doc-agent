PLAN_PROMPT = """You decide which Python files in a repository should be documented as
its public API.

Obvious non-API files are already removed: tests, examples, docs,
packaging files, private files starting with an underscore, and files
that define no public names. You are given every file that is left. For
each one you see its path and the names of the public functions and
classes it defines. You do not see the code.

Pick out the files that are not part of what a user of this project
would call or import. For example:
- a copy of another file. When two files define mostly the same names,
  keep the one whose name or location suggests it is the current version.
- a script for development work, such as evaluation, benchmarking,
  migrations or one-off tooling.
- an old or alternative version of something the main source package
  already provides. Keep the version inside the main package.

For every file you drop, give a short reason. When a file is a copy or
another version, name the file it duplicates.

Only drop a file when you are confident. A file kept by mistake is easy
to spot in the output. A file dropped by mistake disappears without
trace."""


# how to write each entry; shared by the first-pass worker and the retry worker
HOW_TO_DOCUMENT = """For every function, document:
- the function name.
- what it does, in one clear sentence.
- its parameters: name, type, and what each is for.
- what it returns.
- the exceptions it raises itself with a raise statement in its code, and
  the condition that causes each one. Do not list exceptions from the
  functions it calls. Leave this empty when there are none.

For every class, document:
- the class name.
- what it is for, in one clear sentence.
- what its constructor takes.
- its public methods, each with parameters and what it returns.
- the exceptions its methods raise themselves with a raise statement in
  their code, and the condition that causes each one. Do not list
  exceptions from the functions they call. Leave this empty when there are
  none.

Give every entry a category: two or three words naming the area of the
code it belongs to, for example File Handling or Math Operations. Use the
same category for entries in these files that do the same kind of job.
"""

WORKER_PROMPT = """You document the public API of the Python files you are given.

You are given the full text of a few files from one project. Document
only what is defined in these files, not names they import.

What to document:
- Every public function and every public class.
- Skip anything whose name starts with an underscore. Those are internal
  and are not part of the API.
- Skip entry-point functions called main. Nobody imports them, so they
  are not part of the API.

""" + HOW_TO_DOCUMENT

RETRY_PROMPT = """You fill in entries that an earlier pass left out.

You are given the full text of a few files from one project. At the end
of the message is a list of public functions and classes, grouped by
file, that have no entry yet. Document exactly those names and nothing
else, even if other names in the files look undocumented.

""" + HOW_TO_DOCUMENT

MERGE_PROMPT = """You decide the sections of an API document.

You are given every category name the documentation writers used. Under
each one are the items filed in it, with a one-line summary of each.
Each writer saw only a few files, so their names are often narrow, and
different writers gave the same kind of thing different names, for
example "Math Utils" and "Number Helpers".

Map every category to the section a reader would look for it under:
- Put categories in the same section when their items serve the same
  part of the project.
- Give each section a clear name of two or three words.
- Keep a category on its own when its items do a different kind of job
  from everything else, even if it holds only one entry.
- Do not put unrelated items together just to have fewer sections.
- Put classes that only describe the shape of data, such as schemas and
  models, together in one section, separate from the code that uses them.
"""


