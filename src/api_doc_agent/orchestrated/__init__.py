"""v2: orchestrator plus parallel workers.

The steps run in this order. graph.py wires them together.

    scan    find the .py files and the public names in each       (code)
    plan    Terra drops files that are not part of the API        (model)
    batch   group the kept files into batches                     (code)
    worker  one Luna call per batch, all running at once          (model)
    check   compare what was documented with what scan found      (code)
    retry   send names no worker documented back to Luna, up to MAX_RETRIES times   (model)
    render  write api_documentation.md                            (code)

Support files: state.py (the shapes), models.py (the two models),
usage.py (tokens, time and cost), run_report.py (run_report.json).
"""
