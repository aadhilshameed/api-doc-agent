"""The three model objects.

load_dotenv() runs first, so the API key is in the environment before any model is created.
"""
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()

# orchestrator: decides which files to drop
orchestrator_model = ChatOpenAI(
    model="gpt-6.1-terra",
    use_responses_api=True,
    reasoning={"effort": "medium"},
    max_retries=3,
)

# workers: one call per batch, document the files
worker_model = ChatOpenAI(
    model="gpt-6-luna",
    use_responses_api=True,
    reasoning={"effort": "high"},
    max_retries=3,
)

# merge: turns the workers' categories into the document's sections
merge_model = ChatOpenAI(
    model="gpt-6-luna",
    use_responses_api=True,
    reasoning={"effort": "medium"},
    max_retries=3,
)
