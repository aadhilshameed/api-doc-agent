# API Documentation Agent

A system that reads a Python codebase and writes API documentation for it.

There are two versions in this repo:

| | Version 1: single agent | Version 2.1: orchestrator and workers |
| --- | --- | --- |
| Shape | One model in a loop with three tools | A LangGraph pipeline: code steps, one planning call, parallel worker calls, and a retry for anything the workers missed |
| Models | Gemini 3.6 Flash (later ported to GPT-6.1 Terra) | GPT-6.1 Terra plans, GPT-6 Luna writes |
| Where | `hand-built/`, `src/api_doc_agent/single_agent/` | `src/api_doc_agent/orchestrated/` |
| Input tokens on `pallets/click` | 1.18M to 1.61M | 85,584 to 100,262 |
| Output tokens on `pallets/click` | 28,561 to 41,278 | 33,670 to 35,096 |
| Cost per run on `pallets/click` | $0.38 | $0.020 to $0.027 |
| Time per run on `pallets/click` | 153 s | 82 to 85 s |

The two versions ran on different models, so the costs are not directly comparable.

Version 1 worked, but every file it read stayed in the conversation, so it paid for the same code again and again. Version 2 was built to fix that, and to fix the other limitations version 1 left behind (listed in section 4). Version 2.1 is its current form.

---

## 1. Repository layout

```
api-doc-agent/
├── README.md
├── api_documentation.md            an earlier v2 run on this repo, kept as example output
├── pyproject.toml, uv.lock         dependencies (uv project)
├── hand-built/
│   └── api_doc_agent.py            v1, the loop written by hand on Gemini
├── src/api_doc_agent/
│   ├── single_agent/               v1, the LangGraph port, now on GPT-6.1 Terra
│   │   ├── agent.py                the agent: model, tools, graph and run
│   │   └── prompt.py               the system prompt
│   └── orchestrated/               v2.1, one file per step
│       ├── graph.py                builds the graph and runs it
│       ├── state.py                the shape of the graph state
│       ├── models.py               the two model objects
│       ├── prompt.py               the plan, worker and retry prompts
│       ├── schema.py               Pydantic shapes for what the models must return
│       ├── scan.py  plan.py  batch.py  worker.py  check.py  render.py
│       ├── run_report.py           writes run_report.json: a record of everything in the run
│       └── usage.py                tokens, time and cost of every model call
└── evaluation/
    ├── make_test_repos.py          the six v1 test fixtures, with a checker
    └── verify.py                   v1 checks on a real repo
```

---

## 2. Version 2.1: how it works

### The steps

| Step | Done by | What it does |
| --- | --- | --- |
| scan | code | Walks the repo and finds every `.py` file with its public functions and classes |
| plan | Terra | Looks at all file paths and names at once and drops files that are not part of the API, with a reason for each |
| batch | code | Packs the kept files into batches of at most 150,000 characters |
| worker | Luna, one call per batch, all at once | Reads its batch and returns a list of structured entries, one for each public function or class |
| check | code | Compares what the workers documented with the public names in the files Terra kept |
| retry | Luna, only when check finds a missing name, at most 2 times | Documents just the missing names, then check runs again |
| render | code | Builds `api_documentation.md`, one section per module, like Sphinx and pdoc |

```mermaid
flowchart LR
    S([START]) --> scan --> plan --> batch
    batch -->|one Send per batch| W1[worker]
    batch --> W2[worker]
    batch --> W3[worker]
    W1 --> check
    W2 --> check
    W3 --> check
    check -->|names missing| R[retry worker]
    R --> check
    check -->|all documented| render --> E([END])
```

### What Terra sees and what the workers see

The orchestrator sees wide and shallow (every path and every name, but no code). The workers see narrow and deep (the full code, but only their own batch).

The scan node (code) walks the repo and removes the files that are obviously not part of the API: test files, private files (names starting with `_`), tooling files such as `setup.py`, and folders such as `tests/`, `docs/`, `examples/` and virtual environments. Then it reads each remaining `.py` file with Python's `ast` module and lists the public functions and classes in it. So, "which names in this file are public?" has one right answer, and code gives it without asking a model.

The resulting list of paths and names goes to the plan node, where the orchestrator (Terra) answers a different question: "do these files need to be documented?" That needs judgement, and it needs the whole repo at once, so a model with the global view does it. For example, it drops legacy copies and dev scripts. Later, the check node uses the same list from scan as its answer key.

### Why this counts as an orchestrator

What makes a workflow different from an orchestrator and workers:

- **Workflow:** the steps are fixed in code.
- **Orchestrator and workers:** the orchestrator decides the subtasks for the workers at runtime.

In version 2.1, Terra decides at runtime which files the workers get, so it is an orchestrator.

### What each model returns

Every model call returns a structured Pydantic output, set by the schemas in `orchestrated/schema.py`. This is a small part of the schema used by the worker node:

```python
class DocEntry(BaseModel):
    file: str = Field(description="the path of the file this is defined in, exactly as given")
    name: str = Field(description="the name of the function or class")
    kind: Literal["function", "class"]
```

Here, `kind` can only be one of two values, `function` or `class`, because `Literal` restricts it. Some fields also have a description, which tells the model what output is expected. These field descriptions are treated as part of the prompt. See `orchestrated/schema.py` for all the schemas.

### The model's output is checked by code

The output of each model is checked by code before it is used:

- **Plan:** if the orchestrator (Terra) returns a path to drop that it was never given, a message is printed and the drop is ignored.
- **Workers:** if a worker returns an entry whose file is not in the batch it was given, a message is printed and the entry is dropped.
- **Check:** if a public name has no entry, a retry worker gets just that name and its file, at most 2 times. The log and `run_report.json` name every missing entry, what each retry fixed, and anything still missing.

### Why switch models

Price per million tokens:

| Model | Used for | Input | Cached input | Output |
| --- | --- | --- | --- | --- |
| GPT-6.1 Terra, effort medium | v2.1 plan | $1.00 | $0.05 | $5.00 |
| GPT-6 Luna, effort high | v2.1 workers and retry | $0.10 | $0.01 | $0.50 |
| Gemini 3.6 Flash and 3.8 Flash (until 31 December 2026 / from 1 January 2027) | v1 | $0.75 / $1.50 | $0.075 / $0.15 | $3.75 / $7.50 |

The orchestrator (Terra) has one small job. It looks at the list of file paths and the public function and class names in each file, and then decides which files to drop. So its input is short, and the plan call costs very little even with the stronger model.

However, this small job carries a big responsibility. Every file it keeps goes to a worker, and every file it drops is never documented. Moreover, the check node cannot catch a file that was dropped by mistake, because it only checks the files that were kept. Hence, this is the one step where saving money on the model is not worth the risk.

The workers are the opposite. Each one reads the full code of every file in the batch it is given, so together they carry almost all the tokens of a run. On the other hand, their job is narrower: document what is in front of them, in the shape the schema sets. So they get the cheapest model (Luna), and so does the retry step.

I moved off Gemini for four reasons:

1. Terra 6.1 is newer (October 2026, against September 2026 for Gemini 3.8 Flash, which is the newer version of 3.6 Flash).
2. In my AI Project (a second semester course at my university), I compared several models on an image extraction task, and Gemini 3.6 Flash and 3.8 Flash were both the slowest to finish. Gemini took a median of 8.7 s per letter, against 3.5 s for Terra (medium). This is time per task, not output speed.
3. Gemini 3.6 Flash has been on a discounted price since August 2026 ($0.75 input, $3.75 output per million tokens), and the price doubles from January 2027. From then on, Terra's price per token is a third lower than Gemini's.
4. I wanted hands-on experience with the OpenAI API, which I had not used much before.

---

## 3. Results on `pallets/click`

Target: `pallets/click`. Scan kept 10 files (372,226 characters). The rest were tests, docs, examples or files with no public names.

| | v1: 4 runs (3 in September, 1 on 2 December) | v2: 3 runs (30 November and 2 December) | v2.1: 3 runs (2 December) |
| --- | --- | --- | --- |
| Models | Gemini 3.6 Flash | Terra and Luna | Terra and Luna |
| Model calls | 16 to 20 | 5 (1 plan, 3 workers, 1 to choose sections) | 4 to 5 (1 plan, 3 workers, 1 retry when needed) |
| Input tokens | 1,176,730 to 1,609,436 | 88,165 to 88,211 | 85,584 to 100,262 |
| Output tokens | 28,561 to 41,278 | 34,800 to 42,586 | 33,670 to 35,096 |
| **Entries (out of 107)** | **98 to 107: one run left out 9, and another left out 1, without any sign** | **105 to 107: every missing entry is printed by name** | **107 in all 3 runs: one run missed 2, and the retry added them** |
| **Sections** | **10 to 13, grouped by what the functions and classes have in common** | **13 to 14, grouped by what the functions and classes have in common** | **10, one per module (file), the same every run** |
| Wall time | 153 s | 87 to 122 s | 82 to 85 s |
| Cost | $0.38 | $0.021 to $0.030 | $0.020 to $0.027 |

### Version 1 against version 2.1

| | v1 | v2.1 | Change |
| --- | --- | --- | --- |
| Input tokens | 1.18M to 1.61M | 85,584 to 100,262 | **12 to 19 times fewer** |
| Output tokens | 28,561 to 41,278 | 33,670 to 35,096 | about the same |
| Entries left out (out of 107) | 0 to 9, without any sign | 0 in all 3 runs | missing names are caught and retried |
| Sections | 10 to 13, by what the items have in common | 10, one per module | the same every run |
| Wall time | 153 s | 82 to 85 s | **about 1.8 times faster** |
| Cost per run | $0.38 | $0.020 to $0.027 | **14 to 19 times cheaper**: Terra only plans (one small call), and the much cheaper Luna does the subtasks, which carry almost all the tokens |

### Why the merge node was retired

In v2, every worker gave each function or class a category (two or three words naming what it does), and a merge node (Luna, retired in v2.1) then looked at all the category names the workers produced and grouped them into broader categories, which became the sections of the document. This is what it did in one v2 run:

```mermaid
flowchart TB
    a[Error Handling] --> s1[CLI Errors]
    b[CLI Exceptions] --> s1
    d[Option Handling] --> s2[Parameter Handling]
    e[Argument Handling] --> s2
```

On top are the workers' category names, and below are the sections the merge node chose. The idea was sound: each worker saw only its own files, so a step with the view of the whole project could pull their names together. However, the sections were not the same across runs: the three v2 runs gave 13 and 14 sections, with different names each time. For example, the same worker category ended up in a different section from one run to the next:

```mermaid
flowchart TB
    T[Terminal Interaction] -->|run 2| T2[Terminal Interaction]
    T -->|run 3| T3[Terminal Utilities]
    P[Parameter Types] -->|run 2| P2[Parameter Types]
    P -->|run 3| P3[Parameter Handling]
```

The reason being, it was hard to tell the model exactly how broad a section should be. So I looked at how the most widely used API documentation tools (Sphinx and pdoc) do it, and they group the document by module. Hence, v2.1 drops the merge node and groups the document by module (file) in code, so it gives the same 10 sections on every run. Moreover, v2.1 adds a retry for any public name the workers missed.

---

## 4. Version 1 limitations addressed in version 2.1

| v1 limitation | v2.1 |
| --- | --- |
| File contents stay in the conversation, so input reached 1.5M tokens against 93K of source | **Fixed.** Each worker sees only its batch. The total input tokens across all the model calls on click: 85,584 to 100,262 |
| Categories are re-derived every run, so the organisation is not reproducible | **Fixed.** The document is grouped by module in code, so the layout is the same every run |
| The agent read each batch, wrote its documentation and called `write_doc` to append it to the file. So a category split between batches could not be merged | **Fixed.** Render builds the whole document once, at the end |
| `.invoke()` gives no sign of progress | **Fixed.** `graph.stream()` prints each step as it finishes |
| `written_this_run` lives as long as the session | **Fixed.** Gone, since the file is written once |
| A dropped entry gives no signal | **Fixed.** The check node lists every missing, extra, private or duplicated name by file |

---

## 5. Version 2.1: known limitations

| Limitation | Effect |
| --- | --- |
| Terra sees the file paths and their public function and class names, but not the code | A copied file with renamed functions would not be recognised as a copy |
| A name counts as public when it has no leading underscore. The package's `__init__.py` is not read, so neither its `__all__` list nor the names it imports decide what is public | Small internal helpers that a library does not export (for example `hidden_prompt_func` in click) are still documented |
| The quality of the document has not been checked | The check node only confirms that every public name has an entry, not that each description is correct |

---

## 6. Running version 2.1

Needs Python 3.14, [uv](https://docs.astral.sh/uv/) and an OpenAI API key.

```bash
git clone https://github.com/aadhilshameed/api-doc-agent.git
cd api-doc-agent
uv sync
```

Copy `.env.example` to `.env` and put your key after `OPENAI_API_KEY=`. Never commit `.env`.

```bash
uv run python -m api_doc_agent.orchestrated.graph path/to/repo
```

`-m` runs the module by its import name, so it is written with dots and without `.py`. Without a path, it documents this repo.

The document is written to `api_documentation.md` inside the target folder. The terminal shows each step as it finishes, then the check report (with any retries and the names they fixed), and a table of tokens, time and cost for every model call. It also writes `run_report.json` next to the document, with a full record of the run. If Langfuse keys are in `.env`, each run is also traced in Langfuse.

---

## 7. Version 1: the single agent

### How it works

The agent has three tools:

- **`list_files`:** lists the `.py` files in the path, grouped into batches of at most 150,000 characters.
- **`read_file`:** returns the text of one file.
- **`write_doc`:** writes text to the document. The first write in a run creates the file, and later writes append.

The model gets the path and the system prompt. It calls `list_files`, then for each batch decides which files are worth documenting, reads them, and writes the documentation for that batch. The loop ends when the model replies with no tool call.

```mermaid
flowchart TD
    S([START]) --> M[model_node]
    M --> C{should_continue}
    C -->|llm_calls > 30| E([END])
    C -->|no tool calls| E
    C -->|tool calls| T[tool_node]
    T --> M
```

LangChain provides the model object, the tools and the message classes. LangGraph holds the state and decides what runs next. No node ever calls another, because every arrow passes through LangGraph.

The state has two keys. `messages` uses the `operator.add` reducer, so new messages are appended. `llm_calls` has no reducer, so the new value replaces the old one.

**Design decisions:**

1. `list_files` batches by size, because one `write_doc` call must stay under the model's output limit.
2. Code filters by `.py`, and the model decides which of those files matter.
3. `write_doc` decides between creating and appending, so the model can never get that wrong.
4. Tools return errors as strings instead of raising. So the run does not crash, and the model can see the error and correct itself.
5. Retry catches only `GoogleRateLimitError` (429) and `GoogleAPIError` (5xx). The shared parent `ChatGoogleGenerativeAIError` also covers 400 and 401, so catching it would retry a bad API key four times. I checked the class tree with `__mro__` before deciding.

### Results (September, Gemini 3.6 Flash)

Target: `pallets/click`, 90 Python files, 29,121 lines. The agent read 11 files and skipped the other 79 using the skip rules in the prompt.

| | Run 1 | Run 2 | Run 3 |
| --- | --- | --- | --- |
| Batch budget (characters) | 60,000 | 150,000 | 150,000 |
| Model calls | 20 | 17 | 18 |
| Tool calls (`list_files` / `read_file` / `write_doc`) | 1 / 11 / 7 | 1 / 11 / 4 | 1 / 12 / 4 |
| Entries | 107 | 106 | 107 |
| Categories | 10 | 10 | 13 |
| Output bytes | 90,503 | 67,842 | 79,893 |
| Input tokens | 1,609,436 | 1,407,436 | 1,471,499 |
| Output tokens | 28,561 | 41,278 | 36,822 |

Run 2 left out one public function (`hidden_prompt_func` in `termui.py`), and nothing in the output showed that anything was missing. None of the runs had duplicates or private names, and the eight main classes I checked were in all three. The content was close to stable across runs, but the categories were not.

### Fixtures

Checking click by hand is not practical, because nobody knows the right answer for 90 files. So I built six small folders, each with a known right answer:

| Fixture | What it tests | Result |
| --- | --- | --- |
| A | Public versus private names in a flat folder | Skipped all private names |
| B | A test file next to the source, with no `tests/` folder | Skipped it from the filename alone |
| C | `src/`, `tests/`, `docs/`, `setup.py`, and an `__init__.py` that only re-exports | Documented each name only where it is defined |
| D | Docstrings that contradict the code, and a file with no docstrings | Documented the code, not the docstring |
| E | The same name in two modules, inheritance, nested functions, decorators | Documented both functions, skipped the nested one |
| F | Nothing public to document | Said there was nothing to document |

The fixtures caught two real bugs. First, the prompt said to document each **name** once, so the same name in two modules lost one entry. It now says each **definition**. Second, the checker itself was broken: it reported PASS on fixture F even though test functions were documented, because heading labels had changed.

### Findings

**1. A run can succeed and still be wrong.** An early run produced 126 entries: zero classes and 61 private internals. The prompt said "for every function you find", and the model did exactly that. The fix was a prompt change.

**2. It reads the code, not the docstring.** A function documented as returning True for odd numbers was described as "True when n is even", which is what the code does. A class with no docstring was correctly described as a token bucket, a term that appears nowhere in the source.

**3. Order in the prompt changed the cost, not the output.** The skip rules sat below the instruction to read every file in a batch. So the agent read every test file, then correctly documented none of them. Moving the rules up cut a run from 31 calls and rising to 20. The output was already right, so nothing in it showed the waste.

**4. It corrected its own hallucination.** In one run it called `read_file` on a path that does not exist. The tool returned the error as a string, and the next call used the right path. If the tool had raised, the run would have died.

**5. Where the tokens went.** The source was about 93,000 tokens, but input was 1.4M to 1.6M, because every call resends the whole conversation and every file read stays in it. Raising the batch budget from 60,000 to 150,000 characters cut model calls from 20 to 17 but input by only 12 percent. So batch size was never the problem: keeping read files in the conversation was. That finding is what version 2 is built on.

### Running version 1

The September results above came from the LangGraph version on Gemini, run as a notebook in Colab. That notebook is no longer in the repo, but it is kept under the git tag `v1-gemini`. The first version, with the loop written by hand on Gemini, is in `hand-built/`. It was first written in Colab, so I changed only what it needed to run as a plain script: the API key comes from `.env`, the folder to document is set in `TARGET_REPO`, the model is `gemini-3.6-flash` (since `gemini-2.5-flash` is now closed to new users), and the loop stops after 30 model calls. The Colab original is kept under the same tag.

While converting it, I found that its retry never worked. It caught `ResourceExhausted` from `google.api_core`, but the `google-genai` SDK raises its own `errors.ClientError` with code 429. So the retry never caught a single rate limit, and the 13 second sleep after every call is what really kept it under the limit. It now catches `ClientError` and retries only on 429.

To run it, add `GEMINI_API_KEY=` with your key to `.env`, set `TARGET_REPO` at the top of the file, then run it by path (it is a plain script, not part of the package):

```bash
uv run python hand-built/api_doc_agent.py
```

`src/api_doc_agent/single_agent/agent.py` is the LangGraph version of the agent, ported to GPT-6.1 Terra. Set `target_repo` at the bottom of the file, then run:

```bash
uv run python -m api_doc_agent.single_agent.agent
```
