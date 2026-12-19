import json
import os
import sys
import time
from datetime import datetime

from dotenv import load_dotenv

load_dotenv()

from langchain_openai import ChatOpenAI
from langfuse.langchain import CallbackHandler

#initialise the model
model = ChatOpenAI(
    model = "gpt-6.1-terra",
    temperature = None,
    max_tokens = 20000,
    timeout = 600,
    max_retries = 3, 
    #openai retries only the errors that are worth retrying
    use_responses_api=True,
    reasoning={"effort": "medium"},
    
)

from langchain_core.tools import tool
from typing import Annotated


@tool
def read_file(path: Annotated[str, "the location of the file to read"]) -> str:
  
  """ Reads a text file in the path and returns it as a string.
  This function only reads readable text files like .py, .txt, .md, .csv but not binary files like .docx, .jpg or .pdf
    """
  try:
    with open(path, 'r', encoding='utf-8') as f: #to open a file to read
      return f.read()
  except FileNotFoundError:
    return f'Error: {path} not found'
  except Exception as e:
    return f'Error: {e}'  
    #error is an error object and it gets conveted into string automatically by f string


@tool
def list_files(path: Annotated[str, "the location of the folder/directory"]) -> list:
  """Lists all the .py files under the path which are grouped in batches.

  The funnction returns a list of batches. Each batch is a list of full file paths that
  are small enough to be read together in one go.
  """
  if not os.path.exists(path):
    return f"Error: the path: {path} does not exist"
  try:
    files = []
    for dirpath, dirnames, filenames in os.walk(path):
      for filename in filenames:
        if filename.endswith('.py'):
          full = os.path.join(dirpath, filename)
          files.append((full, os.path.getsize(full)))
          #.getsize() returns bytes
          #Every ASCII character is exactly 1 byte in UTF-8

    if not files:
      return f"Message: the path: {path} has no .py file"

    budget = 150000          # characters per batch, roughly 37.5k tokens
    batches, current, used = [], [], 0
    for full, size in files:
      if current and used + size > budget:
        batches.append(current)
        current, used = [], 0
      current.append(full)
      used += size
    if current:
      batches.append(current)

    return batches
  except Exception as e:
    return f'Error: {e}'

#function to write the doc

# First write to a path truncates, later writes append. The model never tracks which.
# Session-scoped, not run-scoped, so it must be cleared before each run.
written_this_run = set()

@tool
def write_doc(path: Annotated[str, "the full location of the file to write"], text: Annotated[str, "the text to be written in the file"]) -> str:
  """Writes documentation text to a .md file.

  Call this repeatedly with the same path to build up one document. The
  first call to a path starts the file fresh, and every later call to that
  same path adds to the end of it. You do not need to manage this, and you
  do not need to re-send text you have already written.
    """
  try:
    if path not in written_this_run:
      mode = 'w' #'w' overwrites if the file already exists
      written_this_run.add(path)
    else:
      mode = 'a' #'a' for appending to the existing file
    with open(path, mode , encoding='utf-8') as f:
        f.write(text)
    return f'Documentation successfully written to {path}'
  except Exception as e:
    return f'Error: {e}'

#To check if all the tools declaration is done correctly

#print(write_doc.name)
#print(write_doc.description)
#print(write_doc.args)


#model is an object without tools

tools = [list_files, read_file, write_doc]
#tools is a list of tool objects

tools_by_name = {tool.name: tool for tool in tools}
#tool name to tool object dict


#model_with_tools is an object with tools
model_with_tools = model.bind_tools(tools)


from langchain_core.messages import AnyMessage
#AnyMessage covers: SystemMessage, HumanMessage, AIMessage, ToolMessage
from typing_extensions import TypedDict, Annotated
import operator

#MessagesState is the state schema

class MessagesState(TypedDict):
    # operator.add is the reducer: when a node returns messages, the new list is
    # concatenated onto the existing one. [msg1, msg2] + [msg3] -> [msg1, msg2, msg3].
    # Without Annotated the default is replace, so each node's return would wipe
    # the history and the model would lose all memory of what it had already done.

    messages: Annotated[list[AnyMessage], operator.add]
    llm_calls: int
    usage: Annotated[list[dict], operator.add]    # one record per model call: tokens and seconds

from langchain_core.messages import SystemMessage
from api_doc_agent.single_agent.prompt import SYSTEM_PROMPT
from api_doc_agent.orchestrated.usage import cost_of    # same prices as v2.1, so the costs compare



def model_node(state: MessagesState):
    """LLM decides to use any tools or not"""

    start = time.perf_counter()
    response = model_with_tools.invoke([SystemMessage(content = SYSTEM_PROMPT)] + state["messages"])
    seconds = time.perf_counter() - start

    # the token counts are on the reply itself; cache_read is the part of the input OpenAI reused
    usage = response.usage_metadata or {}
    record = {
        "step": "agent",
        "model": model.model_name,
        "input_tokens": usage.get("input_tokens", 0),
        "cached_tokens": usage.get("input_token_details", {}).get("cache_read", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "seconds": round(seconds, 1),
    }

    return {
        "messages": [response],
        "llm_calls": state.get('llm_calls', 0) + 1,
        "usage": [record],
    }

# langchain_google_genai turns Gemini's raw response (candidates -> content ->
# parts) into an AIMessage with .tool_calls. In the hand-built version this was manual

from langchain_core.messages import ToolMessage


def tool_node(state: MessagesState):
    """Performs the tool call"""

    tool_responses = []

    # The model's request sits in the last message. .tool_calls is a list,
    # because a model can ask for several tools in one response.
    for tool_call in state["messages"][-1].tool_calls:

        # Each tool_call is a dict with name, args and a unique id.
        # Look the name up in tools_by_name to get the Tool object itself.
        # This dict lookup replaces the if/elif chain of the hand-built version.
        tool = tools_by_name[tool_call["name"]]

        #tool decorator turned the function into a Tool object, so it is run with
        # .invoke() rather than called directly.
        tool_response = tool.invoke(tool_call["args"])

        # The id goes back with the result so the model can pair each answer to
        # the request that produced it. Names are not enough: read_file can be
        # called three times in one turn on three different files.
        tool_responses.append(ToolMessage(content=tool_response, tool_call_id=tool_call["id"]))

    # Nodes return a state update, not a value. Only the keys that changed, and
    # messages goes back as a list because the reducer concatenates lists.
    return {"messages": tool_responses}

from typing import Literal
from langgraph.graph import StateGraph, START, END


MAX_LLM_CALLS = 50    # a fuse against a runaway loop, set high enough that a normal run never reaches it


def should_continue(state: MessagesState) -> Literal["tool_node", END]:
    #python ignores the type hit.. its for me and the editor
    """Decide if we should continue the loop or stop based upon whether the LLM made a tool call"""

    if state.get("llm_calls", 0) >= MAX_LLM_CALLS:
      print(f"\nStopped: reached the cap of {MAX_LLM_CALLS} model calls before the agent finished.")
      return END

    messages = state["messages"]
    last_message = messages[-1]

    # If the LLM makes a tool call, then perform an action
    if last_message.tool_calls:

      #if tool_calls = [], then it is treated as FALSE
      #non-empty list as TRUE
        return "tool_node"



    # Otherwise, we stop (reply to the user)
    return END

#The agent is built using the StateGraph class
# and compiled using the compile method.

# Build workflow
#says messages state is the structure of the message
agent_builder = StateGraph(MessagesState)

# Add nodes
agent_builder.add_node("model_node", model_node) #"label", function
agent_builder.add_node("tool_node", tool_node)

# Add edges to connect nodes
agent_builder.add_edge(START, "model_node")
agent_builder.add_conditional_edges(
    "model_node",
    should_continue,
    ["tool_node", END]
)
agent_builder.add_edge("tool_node", "model_node")
#this agent_builder is a blueprint
#a record of "these nodes exist, these edges connect them."
#You cannot run a blueprint


# Compile the agent
agent = agent_builder.compile()
#compile makes the agent a runnable object and also validates everything
#it raises an error if any of it doesn't match

# Show the agent - works only in google colab
#from IPython.display import Image, display
#display(Image(agent.get_graph(xray=True).draw_mermaid_png()))

# Invoke
from langchain_core.messages import HumanMessage

DEFAULT_ROOT = r"C:\Users\shadh\Desktop\test-repos\click"


def write_run_report(state, root, wall_seconds, completed):
    """Save tokens, time and cost to run_report.json next to the document, like v2.1 does."""
    usage = state.get("usage", [])
    document_path = os.path.join(root, "api_documentation.md")
    report = {
        "finished_at": datetime.now().isoformat(timespec="seconds"),
        "completed": completed,
        "root": root,
        "model": model.model_name,
        "wall_seconds": round(wall_seconds, 1),
        "total_cost": round(sum(cost_of(record) for record in usage), 4),
        "llm_calls": state.get("llm_calls", 0),
        "hit_call_cap": state.get("llm_calls", 0) >= MAX_LLM_CALLS,
        "input_tokens": sum(record["input_tokens"] for record in usage),
        "cached_tokens": sum(record["cached_tokens"] for record in usage),
        "output_tokens": sum(record["output_tokens"] for record in usage),
        "usage": [dict(record, cost=round(cost_of(record), 6)) for record in usage],
        "document_path": document_path if os.path.exists(document_path) else None,
    }
    path = os.path.join(root, "run_report.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return path, report


def print_usage_report(usage, log_file):
    """One line per model call. The input column grows with every call, because the whole history is sent again."""
    print(f"\n{'call':>4} {'input':>9} {'cached':>9} {'output':>7} {'seconds':>8} {'cost':>9}", file=log_file)
    for number, record in enumerate(usage, start=1):
        print(f"{number:>4} {record['input_tokens']:>9} {record['cached_tokens']:>9} "
              f"{record['output_tokens']:>7} {record['seconds']:>8} ${cost_of(record):>8.4f}", file=log_file)


def print_step(node_name, node_output, log_file):
    """One short line per model call, tool call and tool result, written to the run log instead of whole files."""
    if node_name == "model_node":
        record = node_output["usage"][0]
        print(f"\ncall {node_output['llm_calls']}: input {record['input_tokens']}, cached {record['cached_tokens']}, "
              f"output {record['output_tokens']}, {record['seconds']}s", file=log_file)
        reply = node_output["messages"][0]
        for tool_call in reply.tool_calls:
            print(f"  asks for {tool_call['name']} {tool_call['args'].get('path', '')}", file=log_file)
        if not reply.tool_calls:
            text = reply.text if isinstance(reply.text, str) else reply.text()
            print("  final answer:", text, file=log_file)
    else:
        for m in node_output.get("messages", []):
            text = str(m.content)
            # short results (written, errors, the batch list) in full; file contents only as a length
            print(f"  {text}" if len(text) <= 300 else f"  got {len(text):,} characters", file=log_file)


def run(root):
    written_this_run.clear()   # start a fresh document rather than appending to the last run
    messages = [HumanMessage(content=f"Create API documentation for the python files at the location: {root}")]

    # Langfuse records every model and tool call of this run; it reads its keys from .env
    langfuse_handler = CallbackHandler()
    trace_name = "v1 " + os.path.basename(os.path.normpath(root))

    # the step by step details go to run_log.txt next to the document; the terminal only shows progress
    log_path = os.path.join(root, "run_log.txt")
    log_file = open(log_path, "w", encoding="utf-8")
    # the full stream: every message in full, including the file contents the agent read
    full_log_path = os.path.join(root, "full_log.txt")
    full_log_file = open(full_log_path, "w", encoding="utf-8")
    print("Running. Step by step details:", log_path)

    start = time.perf_counter()
    final_state = None
    completed = False
    try:
        for mode, chunk in agent.stream(
            {"messages": messages},
            stream_mode=["updates", "values"],
            config={"callbacks": [langfuse_handler], "run_name": trace_name},
        ):
            if mode == "updates":
                for node_name, node_output in chunk.items():
                    print_step(node_name, node_output, log_file)
                    print(f"\n===== {node_name} =====", file=full_log_file)
                    for m in node_output.get("messages", []):
                        print(m.pretty_repr(), file=full_log_file)
                    if node_name == "model_node":
                        # one short line per model call, so the terminal shows it is still running and what it is doing
                        asked_for = [f"{c['name']} {os.path.basename(c['args'].get('path', ''))}".strip()
                                     for c in node_output["messages"][0].tool_calls]
                        print(f"  call {node_output['llm_calls']}: {', '.join(asked_for) or 'finished'}")
            else:
                final_state = chunk    # the full state after each step; the last one is the final state
        completed = True
    finally:
        # runs even when the loop crashes, so the tokens already paid for are never lost
        wall_seconds = time.perf_counter() - start
        if final_state is not None:
            report_path, report = write_run_report(final_state, root, wall_seconds, completed)
            print_usage_report(final_state.get("usage", []), log_file)
            if not completed:
                print("\nThe run crashed. The tokens used so far are in", report_path)
        log_file.close()
        full_log_file.close()

    # the short summary, in the terminal and at the end of the log
    summary = (f"\n{report['llm_calls']} model calls, input {report['input_tokens']} "
               f"(cached {report['cached_tokens']}), output {report['output_tokens']}\n"
               f"Total cost ${report['total_cost']:.4f}, wall time {report['wall_seconds']}s\n"
               f"Document: {report['document_path']}\nRun report: {report_path}\nRun log: {log_path}\nFull log: {full_log_path}")
    print(summary)
    with open(log_path, "a", encoding="utf-8") as f:
        print(summary, file=f)
    return final_state


def main():
    # if the output is ever piped (| Tee-Object), Windows makes Python use cp1252, which
    # crashes on characters it does not have; utf-8 can write any character
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_ROOT
    run(root)


# runs only when this file is started directly, not when it is imported
if __name__ == "__main__":
    main()
