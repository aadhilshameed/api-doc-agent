# -*- coding: utf-8 -*-
"""
This notebook is written for Google Colab. It installs its dependencies with !pip and reads the Gemini API key from Colab Secrets under the name Gemini_key. To run it elsewhere, install the packages with pip and set GOOGLE_API_KEY in your environment.
"""

from google import genai
from google.colab import userdata

api_key = userdata.get('Gemini_access_key')
client = genai.Client(api_key = api_key)

#function to read a .py/.txt/.csv ...
#in .docx/.jpg/.pdf it doesnt work since the characters are in binary

def read_file(path):
  try:
    with open(path, 'r', encoding='utf-8') as f: #to open a file to read
      return f.read()
  except FileNotFoundError:
    return f'Error: {path} not found'
  except Exception as e:
    return f'Error: {e}'  #catches any other errors and prints it

# create a small test code file IN Colab to check if it works
with open('my_calculator.py', 'w') as f:
    f.write('''
def calculator(a, b, operation):
    if operation == 'add':
        return a + b
    elif operation == 'subtract':
        return a - b
    elif operation == 'multiply':
        return a * b
    elif operation == 'divide':
        if b == 0:
            return 'cannot divide by zero'
        return a / b
    else:
        return 'operation not defined'
''')

import os
print(os.listdir('.'))

#function to list contents of the folder/directory
def list_files(path):
  try:
      return os.listdir(path)
  except FileNotFoundError:
    return f"Error: the file in the path '{path}' is not found"
  except Exception as e:
    return f'Error: {e}'

print(list_files('/content'))

#function to write the doc
def write_doc(path, text):
  try:
    with open(path, 'w', encoding='utf-8') as f: #'w' erases file completely and then writes fresh
      f.write(text)
      return f'Documentation successfully written to {path}'
  except Exception as e:
    return f'Error: {e}'

# declaring the read_file function
read_file_declaration = {
    "name": "read_file",
    "description": "outputs a string of all the text that is present in the file and the file needs to be in readable text format (cant read binary or any other language)",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "the location of the file which needs to be read",
            },

        },
        "required": ["path"],
    },
}

# declaring the list_files function
list_files_declaration = {
    "name": "list_files",
    "description": "outputs a list of all the files that in present in the path (which is given to the function as input)",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "path is the location of the folder/ directory, where the files needs to be listed",
            },

        },
        "required": ["path"],
    },
}

# declaring the write_doc function
write_doc_declaration = {
    "name": "write_doc",
    "description": "writes a .md file in the path that is provided, with the contents that the LLM wants to write",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "the location of the .md file where it needs to be written (if the file doesnt exist in this location, a new file will be made & then written but if the file is actually present, then the file will be rewritten )",
            },
            "text": {
                "type": "string",
                "description": "the text the LLM wants to write in the .md file",
            },

        },
        "required": ["path", "text"],
    },
}

#retry - backoff logic
import time, random
from google.api_core.exceptions import ResourceExhausted

def call_model(fn, *args, max_retries=5, **kwargs): #*args - positional arguments, **kwags - keyword arguments
# max_retries = 5 -> **kwargs - keyword argument, fn -> *args - pos argument
    for attempt in range(max_retries):
        try:
            result = fn(*args, **kwargs)
            time.sleep(13)          # stay under 5 req/min (one per ~12s)
            return result
        except ResourceExhausted as e:
            wait = (2 ** attempt) * 5 + random.uniform(0, 2)
            print(f"429 (RPM), attempt {attempt+1}, sleeping {wait:.1f}s")
            time.sleep(wait)
    raise RuntimeError("Still 429 after retries — check AI Studio quota panel.")

from google.genai import types

# Configure the client and tools
client = genai.Client(api_key = api_key)
tools = types.Tool(function_declarations=[read_file_declaration, list_files_declaration, write_doc_declaration])
config = types.GenerateContentConfig(tools=[tools])

# Define user prompt
prompt = """You are an API documentation generator. The code files are in the folder /content.

Your task:
1. Use list_files to see what files are in /content.
2. Use read_file to read each Python (.py) file.
3. For every function you find, generate documentation including:
   - the function name
   - what it does (a clear one-line description)
   - its parameters (name, type, what each is for)
   - what it returns

Rules for documentation:
- Format the documentation in clean Markdown, with each function as a section.
- Group related functions under category headings (e.g., Math Operations, String Utilities) based on what they do.
- When you have documented all functions, output the complete documentation.

4.Use write_doc to write the api documentation in a new .md file in the /content location with the name api_doc.md
if the doc already exists, then rewrite it"""

contents = [
    types.Content(role="user", parts=[types.Part(text=prompt)])
]

# Send request with function declarations
response = call_model(client.models.generate_content, model="gemini-2.5-flash", config=config, contents=contents)

function_call = []
for part in response.candidates[0].content.parts:
  if part.function_call is not None:
    function_call.append(part.function_call)

loop_num = 0

while len(function_call) != 0:

  # Append the content from the model's response.
  contents.append(response.candidates[0].content)
  tool_results = []

  for each_function in function_call:
    loop_num += 1
    tool_call = each_function

    if tool_call.name == "read_file":
      result = read_file(tool_call.args['path'])
    elif tool_call.name == "list_files":
      result = list_files(tool_call.args['path'])
    elif tool_call.name == "write_doc":
      result = write_doc(tool_call.args['path'], tool_call.args['text'])
    else:
      result = f'the tool call: {tool_call.name} is not identified'


    # Create a function response part
    tool_results.append(types.Part.from_function_response(
    name=tool_call.name,
    response={"result": result},))

  # Append the function response
  contents.append(types.Content(role="user", parts = tool_results)) #parts needs to be an array and function_respomse_part is one
  # now the content has the original prompt, model response with function calls, each function call's response

  response = call_model(client.models.generate_content, model="gemini-2.5-flash", config=config, contents=contents)

  function_call = []
  for part in response.candidates[0].content.parts:
    if part.function_call is not None:
      function_call.append(part.function_call)

print(response.text)
print(loop_num)