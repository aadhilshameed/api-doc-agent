"""doc_rules: how to write each entry. Both agents use this same text, so the only difference
between their documents comes from how they are built, not from what they were told to write."""

HOW_TO_DOCUMENT = """Signatures (parameter names, types and defaults) are added by code, so do
not write them. You write only what the code cannot say by itself: what
each thing is for and how it behaves.

For every function, document:
- what it does, in one clear sentence.
- each of its parameters: the name exactly as in the code (without * or
  **), and what it is for. Leave out self and cls.
- what it returns. Leave this empty when it returns nothing.
- the exceptions it raises itself with a raise statement in its code, and
  the condition that causes each one. Do not list exceptions from the
  functions it calls. Leave this empty when there are none.

For every class, document:
- what it is for, in one clear sentence.
- each parameter of its constructor, the same way as for a function.
- the exceptions its constructor raises, the same way as for a function.
- each method listed for it, and only those, the same way as for a
  function. Methods that are not listed are private or inherited, and code
  handles them.

For every variable, document:
- what it holds or is for, in one clear sentence.
- leave parameters, returns, raises and methods empty.
"""
