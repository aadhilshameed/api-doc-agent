# API Documentation Agent

An agent that reads a Python codebase and then writes API documentation for it.

---

## 1. Overview

The agent uses three tools:

- **`list_files`** — lists all the `.py` files in the path, grouped into batches of at most 150,000 characters.
- **`read_file`** — reads the file in the given path and returns the text as a string.
- **`write_doc`** — writes the given text in the given path.

The agent is given a path and the system prompt. It calls `list_files` to get the batches, then works through them one at a time: for each batch it decides which files are worth documenting, calls `read_file` on those, and calls `write_doc` with the documentation for that batch. The first write creates `api_doc.md` and later writes append to it. The loop ends when every batch is done and the model replies with no tool call.

---

## 2. Two implementations

There are two implementations in this repo rather than version numbers. Git already tracks versions through commits, so the folders separate two implementations, not two releases.

1. **`hand-built/`** — the reason-act-observe loop written by hand against the Gemini API. It is kept frozen in its original form without any changes.

2. **`langgraph/`** — the same agent ported to the LangGraph framework. Development continues here.

### Repository layout

```
api-doc-agent/
├── README.md
├── hand-built/
│   ├── api_doc_agent.ipynb              the original notebook
│   └── api_doc_agent.py                 exported copy, frozen
├── langgraph/
│   ├── api_doc_agent_langgraph.ipynb    the notebook, written for Colab
│   ├── api_doc_agent_langgraph.py       exported copy of the notebook
│   └── prompt.py                        SYSTEM_PROMPT, imported by the agent
└── evaluation/
    ├── make_test_repos.py               writes the six fixtures, and scores the output
    └── verify.py                        checks a run on a real repo
```

---

## 3. How it works

**The division of labour.** LangChain provides three things: the model object, tool objects, and the message classes (`HumanMessage`, `SystemMessage`, `AIMessage`, `ToolMessage`). The node functions and the `should_continue` function are both written by me. LangGraph holds the state of the graph and decides what runs next based on the graph.

**The graph.**

```mermaid
flowchart TD
    S([START]) --> M[model_node]
    M --> C{should_continue}
    C -->|llm_calls > 30| E([END])
    C -->|no tool calls| E
    C -->|tool calls| T[tool_node]
    T --> M
```

LangGraph is the orchestrator. It hands the state to the appropriate node and routes at a conditional edge by calling `should_continue`. No node ever calls another; every arrow passes through LangGraph.

**The state.** It follows a schema with two keys: `messages` and `llm_calls`. `messages` is a list of `AnyMessage`, and the new list of messages returned by any node gets appended because of the `operator.add` reducer. The value of the old `llm_calls` gets replaced by the new one, since there is no reducer mentioned, so LangGraph uses the default operation, which is to replace.

**One pass through the loop.** The agent gets invoked by the user with a `HumanMessage` passed as the initial state. LangGraph handles the state now and starts from where the graph begins. It moves from START to the model node through an edge and passes the state to it. There, the messages from the state along with the `SYSTEM_PROMPT` get passed to the model object, which makes an HTTP call to the actual model. The response of the model along with the new `llm_calls` gets returned to LangGraph. `llm_calls` is incremented only at the model node, since it represents the total number of times the model is called. LangGraph merges the returned dict, appending to `messages` and replacing `llm_calls`.

LangGraph then sees the conditional edge from the model node and calls `should_continue` to decide which route to take. That function checks two things. Is the total `llm_calls` more than 30? If so, it returns the label END. If not, it checks the second condition: are there any tool calls in the last message from the model? If there are, it returns the `tool_node` label. LangGraph routes to the node that the label points to.

If it was `tool_node`, the current state gets passed there, each tool call gets executed, and it returns a state with all the results contained. LangGraph appends the messages and passes the new state to the model node, the model processes the new information and returns its response, the state gets updated, and LangGraph is again at the same conditional edge. This loop continues until there are no tool calls, and then the graph gets routed to END.

**Design decisions.**

1. `list_files` batches by size, because one `write_doc` argument must stay under the 64K output ceiling of the chosen model.

2. The code filters by `.py`; the model decides which of those are worth documenting. The first is hardcoded, the second is judged.

3. `write_doc` decides truncate-versus-append. The model never controls that decision and hence it can never get it wrong.

4. Tools return error strings rather than raising. So the graph does not end there. Instead, the model learns of the error and changes its decision.

5. Retry catches two specific exceptions: `GoogleRateLimitError`, which handles the 429 rate-limit error, and `GoogleAPIError`, which covers the 5xx server and gateway errors. The shared parent class `ChatGoogleGenerativeAIError` was deliberately not used, because it also covers the 400 and 401 classes, so catching it would mean retrying a bad API key four times with exponential backoff. I checked the inheritance chain with `__mro__` before deciding rather than guessing from the names. It only retries what clears with time, never what is wrong in the request itself.

---

## 4. Results

Target repo was `pallets/click`: 90 Python files, 29,121 lines. The numbers will shift as the project changes. The agent read 11 of those files, 10,496 lines. It skipped the other 79 by applying the skip rules in the prompt, rather than a hardcoded list in the code. These rules describe what to skip, such as test files and example folders, so they hold across projects that name those folders differently.

|                                                       | Run 1      | Run 2      | Run 3      |
| ----------------------------------------------------- | ---------- | ---------- | ---------- |
| Batch budget (chars)                                  | 60,000     | 150,000    | 150,000    |
| Model calls                                           | 20         | 17         | 18         |
| Tool calls (`list_files` / `read_file` / `write_doc`) | 1 / 11 / 7 | 1 / 11 / 4 | 1 / 12 / 4 |
| Entries                                               | 107        | 106        | 107        |
| Categories                                            | 10         | 10         | 13         |
| Output bytes                                          | 90,503     | 67,842     | 79,893     |
| Output lines                                          | 2,532      | 1,897      | 1,983      |
| Input tokens                                          | 1,609,436  | 1,407,436  | 1,471,499  |
| Output tokens                                         | 28,561     | 41,278     | 36,822     |

Every figure in the table is measured. The cost estimate below is the only figure derived from pricing rather than observed.

Three consecutive runs produced 107, 106 and 107 entries. Runs 1 and 3 were identical. Run 2 omitted a single public function, `hidden_prompt_func` in `termui.py`, and nothing in the output indicated anything was missing. All three runs had no duplicate headings or private names, and the eight main public classes I checked (`Command`, `Group`, `Option`, `Argument`, `Context`, `Choice`, `Path`, `CliRunner`) appeared in all three. Run 3 also made an extra `read_file` call on a path that does not exist (hallucinated path).

Run 3 produced 13 categories, splitting one category from runs 1 and 2 into three. The category names also differed between runs even when the grouping was the same. Gemini 3.6 Flash ignores `temperature`, so there is no setting that would make these runs deterministic. The content is close to stable across runs, but the organisation is not.

Across the three runs, input tokens ranged from 1.41M to 1.61M, output from 28,561 to 41,278, and model calls from 17 to 20. The cost per run is roughly €0.30 to €0.40 at current Gemini 3.6 Flash pricing.

---

## 5. Verification

The fixtures verify edge cases where the agent might fail to generate accurate API documentation. Checking correctness manually on click is impractical since nobody knows the expected answer for 90 files, and testing against a single repository will not cover every way the agent can fail. So I built six cases where the agent could plausibly fail, each with a known correct answer. The checker verifies that the expected names are present, that forbidden names are absent, and that there are no duplicates in the documentation.

| Fixture | What it tests | Result |
| ------- | ------------- | ------ |
| A | Public versus private names in a flat folder | Skipped all private names |
| B | A test file in the same flat folder as the source, with no `tests/` directory to signal it | Skipped it on the filename alone |
| C | A realistic tree: `src/`, `tests/`, `docs/`, `setup.py`, and an `__init__.py` that only re-exports | Documented each name only where it is defined |
| D | Docstrings that contradict the code, and a file with no docstrings at all | Documented the code, not the docstring, in every case |
| E | The same name defined in two modules, plus inheritance, nested functions and decorators | Documented both functions, documented inherited methods, skipped the nested inner function, labelled the decorators |
| F | A folder with nothing public to document | Stated there was nothing to document |

The agent passed all six cases. It also labelled the Python decorators correctly, which the prompt never asked for. In fixtures D and E the checker verified the names, but I read the descriptions by hand, since a fluent wrong description passes every automatic check.

**Two critical bugs were caught:**

1. The prompt said to document each **name** exactly once, but in fixture E there were two functions with the same name in different modules doing different things. That rule existed to stop re-exports being documented twice, but it backfired. The prompt was changed to document each **definition** exactly once, so the same name in different files produces different entries.

2. Fixture F exposed a broken checker. The agent documented the test functions, which is a failure, but the checker still reported PASS because it stopped checking after the `(function)` and `(class)` labels were added to the headings.

---

## 6. Findings

**1. A run can succeed and still be wrong.** The agent completed the run on click and generated 126 entries, of which zero were classes and 61 were private internals. It missed click's core classes (`Command`, `Group`, `Option`, `Context` and others) because my prompt said "for every function you find, document..." and the model obeyed literally.

**2. The agent reads the code, not the docstrings.** Fixture D gave the agent three contradicting docstrings and two others with no docstring, to check whether it was reading the code or the docstring. One example of each:

- Function `is_even`: its docstring said the function returns True for odd numbers, but the agent wrote "True when n is even".
- Class `RateBucket`: it had no docstring, but the agent correctly described it as implementing a token bucket algorithm. The name "token bucket" appears nowhere in the source.

**3. The agent caught the implicit exception and missed the explicit one.** `BaseReader.read` has no `raise` anywhere and its docstring says nothing about exceptions. The agent documented `FileNotFoundError` and `OSError` on `read()` because it knew that Python's `open()` raises those. At the same time, it missed the explicit `raise ValueError` in `normalise_email`, even though the prompt asks for exceptions and the conditions that cause them. The same capability that got `open()` right could invent an exception that does not exist, and unlike a hallucinated file path, nothing in the system would catch it.

**4. Every fix was a prompt change; the graph, tools and state were never touched.** Initially the skip rules were under "Rules for documentation", below the step that said to call `read_file` on every file in the batch. So they governed what got documented, not what got read. The agent read every test and example file, then correctly documented none of them. Moving that block above the read instruction, and adding that it should never read a file it had decided to skip, cut the run from 31 calls and climbing to 20. In this case the output was already correct and only the cost was wrong, which is why nothing about the output would have revealed it. Other prompt fixes were: documenting classes, skipping private names, adding exceptions, labels and separators.

**5. Hallucination and self-correction.** In the third run, the agent called `read_file` on `/content/click/decorators.py`, a path that does not exist. The tool returned an error as a string and the agent retried with the correct path on the next call. That worked because the tools return errors as strings instead of raising. If `read_file` had crashed, the graph would have died on a hallucinated path. The failure message included the wrong path, so it became information the model could act on.

**6. Token cost.** The source the agent read was 372,135 characters, roughly 93,000 tokens (estimating 1 token to 4 characters). Input tokens billed were 1.4 to 1.6 million, roughly 16 times the size of the code. The cause is that the model is stateless, every call carries the whole conversation, and `operator.add` only appends. `core.py` was read once and transmitted around 15 times (an estimate). The context window and the tokens billed are different quantities: the conversation held almost 130,000 tokens at its largest, well within the limit, while the 1.5 million is the cumulative input across 18 model calls. When the batch budget was raised from 60,000 to 150,000 characters, the `write_doc` calls dropped from 7 to 4 and model calls from 20 to 17, but input tokens fell only 12%. Batch tuning is not where the cost lives. The cost is that every file read stays in the conversation for the rest of the run, so the fix has to remove them once they are documented.

---

## 7. Known limitations

All the fixes proposed here will be implemented in version 2 of this agent.

| Limitation | Proposed fix |
| ---------- | ------------ |
| File contents stay in state for the whole run, so input tokens reach 1.5M against 93K of source | Drop documented contents from state, and carry forward a JSON list of what has already been written |
| Categories and their names are re-derived every run, so the organisation is not reproducible | Have `write_doc` take JSON instead of markdown, then build the document from that data in code |
| `write_doc` appends to the end of the file, so a category split across batches cannot be merged afterwards | Solved by the JSON change above |
| `.invoke()` returns only when the graph finishes, so a long run gives no sign of progress or where it is stuck | Use `.stream()` |
| `written_this_run` is session-scoped, so a second run in the same session appends to the first | Currently cleared manually before each run. Scoping it to the graph would remove the need |
| A dropped entry produces no signal, as run 2 showed | Parse the source with `ast` to get every public function and class, apply the same skip rules, and compare that list against the headings in the generated document |

---

## 8. Running it

The LangGraph version is written for Google Colab. It installs its dependencies with `!pip` and reads the Gemini API key from Colab Secrets.

**1. Get a Gemini API key** from Google AI Studio.

In Colab, open the key icon in the left sidebar and add a secret named `Gemini_key` with the key as its value. Do not paste the key into a cell.

Outside Colab, install the packages with pip and set `GOOGLE_API_KEY` in your environment instead:

```bash
pip install langgraph langchain-google-genai langchain-core
export GOOGLE_API_KEY="your-key-here"
```

`prompt.py` must sit next to the agent file, since the agent imports `SYSTEM_PROMPT` from it.

**2. Clone a repository to document.**

```bash
git clone --depth 1 https://github.com/pallets/click.git
```

**3. Count the Python files before running.**

```bash
find click -name "*.py" | wc -l
```

The agent stops after 30 model calls, and a run needs roughly one call per file it decides to read plus a few for listing and writing. Click has 90 Python files, of which the agent documented 11, and that took 17 to 20 calls. Counting first costs nothing and avoids a wasted run.

**4. Run the agent.**

```python
written_this_run.clear()

messages = [HumanMessage(content="Create API documentation for the Python files at the location: /content/click")]
messages = agent.invoke({"messages": messages})

for m in messages["messages"]:
    m.pretty_print()
```

The documentation is written to `api_doc.md` inside the folder you pointed it at.

**5. Check the output.**

```python
from verify import summarise, token_usage

summarise("/content/click/api_doc.md")
token_usage(messages)
```

`summarise` reports the entry count, how many are classes, any private names that leaked through, and any duplicate headings. `token_usage` reports what the run cost in tokens.

### Running the fixtures

```python
exec(open("evaluation/make_test_repos.py").read())
create_all()
```

That writes six folders under `/content`, each testing a different way the agent could fail. Point the agent at one, then score the result:

```python
check("test_a")
show("test_d", "is_even")
```

`check` reports whether the expected names are present, whether any forbidden names appear, and whether anything is duplicated. `show` prints what the agent wrote under a given heading, which is needed for fixtures D and E where a fluent but wrong description would pass every automatic check.
