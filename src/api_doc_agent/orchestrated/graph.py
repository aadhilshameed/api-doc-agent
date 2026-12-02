"""Build the graph and run it.

Run with:
    uv run python -m api_doc_agent.orchestrated.graph
    uv run python -m api_doc_agent.orchestrated.graph C:\\path\\to\\repo
"""
import os
import sys
import time

from langfuse.langchain import CallbackHandler
from langgraph.graph import END, START, StateGraph

from api_doc_agent.orchestrated.state import RunState
from api_doc_agent.orchestrated.scan import scan_node
from api_doc_agent.orchestrated.plan import plan_node
from api_doc_agent.orchestrated.batch import batch_node
from api_doc_agent.orchestrated.worker import retry_worker_node, send_batches_to_workers, worker_node
from api_doc_agent.orchestrated.check import check_node, print_check_report, send_missing_back_or_render
from api_doc_agent.orchestrated.render import render_node
from api_doc_agent.orchestrated.run_report import write_run_report
from api_doc_agent.orchestrated.usage import print_usage_report

DEFAULT_ROOT = r"C:\Users\shadh\Desktop\projects\api-doc-agent"


def build_graph():
    graph_builder = StateGraph(RunState)

    graph_builder.add_node("scan_node", scan_node)
    graph_builder.add_node("plan_node", plan_node)
    graph_builder.add_node("batch_node", batch_node)
    graph_builder.add_node("worker_node", worker_node)
    graph_builder.add_node("check_node", check_node)
    graph_builder.add_node("retry_worker_node", retry_worker_node)
    graph_builder.add_node("render_node", render_node)

    graph_builder.add_edge(START, "scan_node")
    graph_builder.add_edge("scan_node", "plan_node")
    graph_builder.add_edge("plan_node", "batch_node")
    graph_builder.add_conditional_edges("batch_node", send_batches_to_workers, ["worker_node"])
    graph_builder.add_edge("worker_node", "check_node")    # fan-in: check waits for every worker
    graph_builder.add_conditional_edges("check_node", send_missing_back_or_render, ["retry_worker_node", "render_node"])
    graph_builder.add_edge("retry_worker_node", "check_node")    # after a retry, check again
    graph_builder.add_edge("render_node", END)

    return graph_builder.compile()


def run(root):
    graph = build_graph()

    # Langfuse records every node and model call of this run; it reads its keys from .env
    langfuse_handler = CallbackHandler()
    trace_name = "v2 " + os.path.basename(os.path.normpath(root))

    start = time.perf_counter()
    final_state = None
    for mode, chunk in graph.stream(
        {"root": root},
        stream_mode=["updates", "values"],
        config={"callbacks": [langfuse_handler], "run_name": trace_name},
    ):
        if mode == "updates":
            print("finished:", ", ".join(chunk.keys()))
        else:
            final_state = chunk
    wall_seconds = time.perf_counter() - start

    report_path = write_run_report(final_state, wall_seconds)

    if not final_state.get("results"):
        print("\nNothing to document.")
        print("Run report:", report_path)
        return final_state

    item_count = sum(len(w.documented_items) for w in final_state["results"])
    steps = [record["step"] for record in final_state.get("usage", [])]
    print(f"\n{steps.count('worker')} workers, {steps.count('retry')} retry calls, {item_count} items")

    print_check_report(final_state["check_report"])
    for entry in final_state.get("retry_history", []):
        print(f"  retry {entry['retry']} fixed: {', '.join(entry['fixed']) or 'nothing'}"
              + (f"; still missing: {', '.join(entry['still_missing'])}" if entry["still_missing"] else ""))

    print_usage_report(final_state.get("usage", []), wall_seconds)

    print("\nWritten to", final_state["document_path"])
    print("Run report:", report_path)
    return final_state


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_ROOT
    run(root)


# runs only when this file is started directly, not when it is imported
if __name__ == "__main__":
    main()
