# API Documentation

## Agent Runtime

### agent.model_node (function)

Invokes the tool-enabled language model with the system prompt and current messages, then updates the model-call count.

**Parameters:**
- `state` (MessagesState): The current agent state containing messages and the optional model-call count.

**Returns:** A state update containing the model response in `messages` and the incremented `llm_calls` count.

**Raises:**
- KeyError if `state` does not contain `messages`.
- Any exception propagated by `model_with_tools.invoke` if prompt construction or model invocation fails.

---

### agent.should_continue (function)

Chooses whether the agent should execute requested tools or stop, enforcing a limit on model calls.

**Parameters:**
- `state` (MessagesState): The current agent state containing the message history and optional model-call count.

**Returns:** `"tool_node"` when the latest message requests tools and the model-call limit has not been exceeded; otherwise returns `END`.

**Raises:**
- KeyError if `state` does not contain `messages`.
- IndexError if the `messages` list is empty.
- AttributeError if the latest message does not have a `tool_calls` attribute.
- TypeError if the value of `llm_calls` cannot be compared with the integer limit.

---

### agent.tool_node (function)

Runs the tools requested in the latest model message and returns their responses as tool messages.

**Parameters:**
- `state` (MessagesState): The current agent state, whose latest message contains tool calls.

**Returns:** A state update whose `messages` value is a list of tool responses.

**Raises:**
- KeyError if `state` lacks `messages`, a tool-call dictionary lacks `name`, `args`, or `id`, or a requested tool name is not present in `tools_by_name`.
- IndexError if the `messages` list is empty.
- AttributeError if the latest message does not have a `tool_calls` attribute.
- Any exception propagated by a tool's `invoke` method if tool invocation fails.
- A validation exception from `ToolMessage` if its response content or tool-call ID is invalid.

---

## Data Models

### agent.MessagesState (class)

Defines the state shape used to hold the agent's message history and model-call count.

**Constructor parameters:**
- `messages` (Annotated[list[AnyMessage], operator.add]): The message history; updates are concatenated with the existing list.
- `llm_calls` (int): The number of times the language model has been called.

---

### orchestrated.RunState (class)

Defines the state dictionary passed between the repository-documentation workflow nodes.

**Constructor parameters:**
- `root` (str): The folder being documented.
- `files` (list[dict]): The files and public names found during repository scanning.
- `kept_files` (list[dict]): The scanned files retained by the planning step.
- `dropped` (list): The files dropped by the planning step, with their reasons.
- `batches` (list[list[str]]): The file-path batches prepared for documentation workers.
- `results` (Annotated[list[WorkerOutput], operator.add]): Worker outputs, combined using `operator.add`.
- `sections` (dict[str, str]): The mapping from worker categories to final document section names.
- `document_path` (str): The path where the completed documentation was written.

---

### orchestrated.WorkerInput (class)

Defines the input dictionary supplied to a worker for one batch of files.

**Constructor parameters:**
- `files` (list[str]): The paths of the files in this worker’s batch.

---

### schema.CategoryMapping (class)

Represents a mapping from an original category name to the category name used in the document.

**Constructor parameters:**
- `original` (str): A category name exactly as given.
- `final` (str): The name the category should appear under in the document.

**Raises:**
- pydantic.ValidationError when supplied values fail field validation.

---

### schema.DocEntry (class)

Represents documentation for a public function or class.

**Constructor parameters:**
- `file` (str): The path of the file where the item is defined, exactly as given.
- `name` (str): The name of the function or class.
- `kind` (Literal["function", "class"]): Whether the documented item is a function or a class.
- `category` (str): A two- or three-word name for the item's area of code.
- `summary` (str): What the item does or is for, in one sentence.
- `parameters` (list[ParameterDoc]): The function's parameters or the class constructor's parameters.
- `returns` (str): What a function returns; empty for a class.
- `raises` (list[str]): The exceptions the item can raise and the conditions that cause them.
- `methods` (list[MethodDoc]): The public methods of a class; empty for a function.

**Raises:**
- pydantic.ValidationError when supplied values fail field validation.

---

### schema.DroppedFile (class)

Represents a file excluded from the public API documentation plan and the reason for excluding it.

**Constructor parameters:**
- `path` (str): The file path exactly as given.
- `reason` (str): Why this file is not part of the public API.

**Raises:**
- pydantic.ValidationError when supplied values fail field validation.

---

### schema.MergeOutput (class)

Represents the category-name mappings produced during document merging.

**Constructor parameters:**
- `mappings` (list[CategoryMapping]): The original category names and their final document names.

**Raises:**
- pydantic.ValidationError when supplied values fail field validation.

---

### schema.MethodDoc (class)

Represents documentation for a public method.

**Constructor parameters:**
- `name` (str): The method's name.
- `summary` (str): What the method does, in one sentence.
- `parameters` (list[ParameterDoc]): The method's parameters and their documentation.
- `returns` (str): What the method returns.
- `raises` (list[str]): The exceptions the method can raise and the conditions that cause them.

**Raises:**
- pydantic.ValidationError when supplied values fail field validation.

---

### schema.ParameterDoc (class)

Represents documentation for a function or method parameter.

**Constructor parameters:**
- `name` (str): The parameter's name as written in the code.
- `type` (str): The kind of value the parameter takes, exactly as written in the code, or an empty string if the code does not specify it.
- `description` (str): What the parameter is for.

**Raises:**
- pydantic.ValidationError when supplied values fail field validation.

---

### schema.PlanOutput (class)

Represents a plan containing files that should be omitted from public API documentation.

**Constructor parameters:**
- `dropped` (list[DroppedFile]): The files excluded from documentation and the reasons for excluding them.

**Raises:**
- pydantic.ValidationError when supplied values fail field validation.

---

### schema.WorkerOutput (class)

Represents the documented items produced by a documentation worker.

**Constructor parameters:**
- `documented_items` (list[DocEntry]): The documented functions and classes.

**Raises:**
- pydantic.ValidationError when supplied values fail field validation.

---

## Documentation Rendering

### orchestrated.render_item (function)

Formats one documented function or class as a Markdown API reference entry.

**Parameters:**
- `item`: A documented item containing its file, name, kind, summary, parameters, return description, exceptions, and methods.

**Returns:** A Markdown string for the documented item.

**Raises:**
- AttributeError if `item` or one of its method or parameter entries lacks an accessed attribute.
- TypeError if `item.file` is not a path value accepted by the path utilities.

---

### orchestrated.render_node (function)

Renders worker results into a categorized Markdown API document and writes it to the repository root.

**Parameters:**
- `state` (RunState): The workflow state containing `results`, the category-to-section `sections` mapping, and the repository `root`.

**Returns:** A dictionary containing `document_path`, the path of the written Markdown file.

**Raises:**
- KeyError if `state` lacks `results`, `sections`, or `root`, or if an item’s category has no section mapping.
- OSError if the output document cannot be opened or written.
- Exceptions raised while formatting an item by `render_item`.

---

## Documentation Workflow

### orchestrated.batch_node (function)

Groups retained file paths into batches whose combined file sizes stay within the configured budget where possible.

**Parameters:**
- `state` (RunState): The workflow state containing `kept_files`.

**Returns:** A dictionary containing `batches`, a list of lists of file paths.

**Raises:**
- KeyError if `state` does not contain `kept_files`.
- OSError if a retained file cannot be inspected by `os.path.getsize`.
- TypeError if a retained file path is not a valid path value.

---

### orchestrated.merge_node (function)

Groups worker items by category, asks the merge model to name final sections, and validates the returned mappings.

**Parameters:**
- `state` (RunState): The workflow state containing worker `results`.

**Returns:** A dictionary containing `sections`, which maps original categories to final section names.

**Raises:**
- KeyError if `state` does not contain `results`.
- Exceptions from the configured language-model invocation or structured-output validation if merging fails or its response cannot be parsed.

---

### orchestrated.plan_node (function)

Asks the planning model which scanned files to drop and returns the retained files and valid drop decisions.

**Parameters:**
- `state` (RunState): The workflow state containing the scanned `files`.

**Returns:** A dictionary containing `kept_files` and `dropped`.

**Raises:**
- KeyError if `state` does not contain `files`.
- Exceptions from the configured language-model invocation or structured-output validation if planning fails or its response cannot be parsed.

---

### orchestrated.scan_node (function)

Scans the repository root in the workflow state and returns the discovered files.

**Parameters:**
- `state` (RunState): The workflow state containing the repository root.

**Returns:** A dictionary with the `files` key set to the results of `scan_repo`.

**Raises:**
- KeyError if `state` does not contain `root`.
- TypeError if the root is not a valid path value.
- OSError if a qualifying Python file cannot be opened or read.

---

### orchestrated.send_batches_to_workers (function)

Creates a worker dispatch for each file batch in the workflow state.

**Parameters:**
- `state` (RunState): The workflow state containing `batches`.

**Returns:** A list of `Send` objects, each directing one batch to `worker_node`.

**Raises:**
- KeyError if `state` does not contain `batches`.
- Exceptions raised by `Send` if a batch dispatch cannot be constructed.

---

### orchestrated.worker_node (function)

Reads a batch of files, asks the documentation model to document them, and returns the worker output.

**Parameters:**
- `worker_input` (WorkerInput): The worker input containing the batch’s file paths.

**Returns:** A dictionary whose `results` value is a one-element list containing the structured worker output.

**Raises:**
- KeyError if `worker_input` does not contain `files`.
- OSError if a batch file cannot be opened or read.
- UnicodeDecodeError if a batch file is not valid UTF-8.
- Exceptions from the configured language-model invocation or structured-output validation if documentation fails or its response cannot be parsed.

---

## File Utilities

### agent.list_files (function)

Finds Python files beneath a directory and groups their paths into size-limited batches.

**Parameters:**
- `path` (Annotated[str, "the location of the folder/directory"]): The directory to search recursively for Python files.

**Returns:** A list of batches, each containing file paths; returns an error or informational message string if the path does not exist, contains no Python files, or a search error occurs.

**Raises:**
- TypeError if `path` is not a valid path value accepted by `os.path.exists`; this check occurs before the function's exception handler.

---

### agent.read_file (function)

Reads a text file and returns its contents or an error message as a string.

**Parameters:**
- `path` (Annotated[str, "the location of the file to read"]): The location of the text file to read.

**Returns:** The file contents as a string, or an error message if reading fails.

---

### agent.write_doc (function)

Writes documentation text to a file, truncating it on the first call for a path and appending on subsequent calls.

**Parameters:**
- `path` (Annotated[str, "the full location of the file to write"]): The location of the documentation file.
- `text` (Annotated[str, "the text to be written in the file"]): The documentation text to write.

**Returns:** A success message after writing, or an error message if writing fails.

---

## Repository Scanning

### orchestrated.is_private_file (function)

Checks whether a Python filename is private, excluding the special double-underscore filenames.

**Parameters:**
- `filename`: The filename to check.

**Returns:** True if the filename starts with a single underscore but not two underscores; otherwise, False.

**Raises:**
- AttributeError if `filename` does not provide the string methods used by the check.

---

### orchestrated.is_test_file (function)

Checks whether a filename follows the project’s test-file naming conventions.

**Parameters:**
- `filename`: The filename to check.

**Returns:** True if the filename starts with `test_` or ends with `_test.py`; otherwise, False.

**Raises:**
- AttributeError if `filename` does not provide the string methods used by the check. 

---

### orchestrated.public_names (function)

Returns the public top-level function, asynchronous function, and class names defined in a Python file.

**Parameters:**
- `path`: The path of the Python file to inspect.

**Returns:** A list of public top-level names, or an empty list if the file has a syntax error or cannot be decoded as UTF-8.

**Raises:**
- OSError if the file cannot be opened or read, such as when it does not exist or access is denied.
- TypeError if `path` is not a valid path value.

---

### orchestrated.scan_repo (function)

Walks a repository and collects Python files that contain public top-level names, skipping excluded directories and files.

**Parameters:**
- `root`: The root directory of the repository to scan.

**Returns:** A list of dictionaries, each containing a qualifying file’s `path` and its `public_names`.

**Raises:**
- TypeError if `root` is not a valid path value.
- OSError if a qualifying Python file cannot be opened or read; directory-walk errors are otherwise suppressed by `os.walk`.

---
