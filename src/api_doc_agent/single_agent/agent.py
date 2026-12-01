import os

from dotenv import load_dotenv

load_dotenv()

from langchain_openai import ChatOpenAI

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

from langchain_core.messages import SystemMessage
from api_doc_agent.single_agent.prompt import SYSTEM_PROMPT



def model_node(state: MessagesState):
    """LLM decides to use any tools or not"""

    return {
        "messages": [model_with_tools.invoke([SystemMessage(content = SYSTEM_PROMPT)] + state["messages"])],
        "llm_calls": state.get('llm_calls', 0) + 1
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


def should_continue(state: MessagesState) -> Literal["tool_node", END]:
    #python ignores the type hit.. its for me and the editor
    """Decide if we should continue the loop or stop based upon whether the LLM made a tool call"""

    #adding a ceiling - so it doesnt run forever
    if state.get("llm_calls", 0) > 30:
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
written_this_run.clear()   # start a fresh document rather than appending to the last run
target_repo = r"C:\Users\shadh\Desktop\projects\vocab-mcp" #r".." so the \s dont cause problen as the escape sequences
messages = [HumanMessage(content=f"Create API documentation for the python files at the location: {target_repo}")]


"""stream_response = agent.stream({"messages": messages})
full = next(stream_response)
for block in stream_response:
  full+=block
messages = [full]

for m in messages:
    m.pretty_print()"""


for each_node_update in agent.stream({"messages": messages}, stream_mode="updates"):
    for node_name, node_output in each_node_update.items():
        print(f"\n===== {node_name} =====")
        for m in node_output.get("messages", []):
            m.pretty_print()