"""merge: Luna turns the workers' categories into the document's sections."""
from langchain_core.messages import HumanMessage, SystemMessage

from api_doc_agent.orchestrated.models import merge_model
from api_doc_agent.orchestrated.state import RunState
from api_doc_agent.orchestrated.usage import call_with_usage
from api_doc_agent.orchestrated.prompt import MERGE_PROMPT
from api_doc_agent.orchestrated.schema import MergeOutput


def merge_node(state: RunState):
    # every category, with the items filed under it
    categories = {}
    for worker_output in state["results"]:
        for item in worker_output.documented_items:
            categories.setdefault(item.category, []).append(f"- {item.name}: {item.summary}")

    category_text = "\n\n".join(
        f"Category: {name}\n" + "\n".join(lines) for name, lines in categories.items()
    )

    merge_output, record = call_with_usage(
        merge_model, MergeOutput,
        [SystemMessage(content=MERGE_PROMPT), HumanMessage(content=category_text)],
        "merge",
    )

    sections = {mapping.original: mapping.final for mapping in merge_output.mappings}

    # code checks that every category came back exactly once
    for name in set(categories) - set(sections):
        print(f"Merge left out a category, keeping its own name: {name}")
        sections[name] = name
    for name in set(sections) - set(categories):
        print(f"Merge named a category that was never given: {name}")
        del sections[name]

    return {"sections": sections, "usage": [record]}
