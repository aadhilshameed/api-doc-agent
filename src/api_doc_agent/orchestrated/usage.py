"""Token counts, time and cost for every model call."""
import time

# US dollars per million tokens: (input, cached input, output)
# check these against OpenAI's pricing page before quoting them
PRICE_PER_MILLION = {
    "gpt-6.1-terra": (1.00, 0.05, 5.00),
    "gpt-6-luna": (0.10, 0.01, 0.50),
}


def call_with_usage(model, schema, messages, step):
    """Call a model for structured output, and also return its token counts and time.

    include_raw=True keeps the raw reply next to the parsed object. The token
    counts only exist on the raw reply, so without it they are thrown away.
    """
    structured_model = model.with_structured_output(schema, strict=True, include_raw=True)

    start = time.perf_counter()
    response = structured_model.invoke(messages)
    seconds = time.perf_counter() - start

    if response["parsed"] is None:
        raise ValueError(f"{step}: the reply did not match {schema.__name__}: {response['parsing_error']}")

    usage = response["raw"].usage_metadata or {}
    record = {
        "step": step,
        "model": model.model_name,
        "input_tokens": usage.get("input_tokens", 0),
        "cached_tokens": usage.get("input_token_details", {}).get("cache_read", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "seconds": round(seconds, 1),
    }
    return response["parsed"], record


def cost_of(record):
    prices = PRICE_PER_MILLION.get(record["model"])
    if prices is None:
        print(f"No price known for {record['model']}, counting it as $0")
        return 0.0
    price_in, price_cached, price_out = prices
    fresh_input = record["input_tokens"] - record["cached_tokens"]
    return (fresh_input * price_in
            + record["cached_tokens"] * price_cached
            + record["output_tokens"] * price_out) / 1_000_000


def print_usage_report(usage, wall_seconds):
    total_cost = 0.0
    worker_seconds = 0.0
    print(f"\n{'step':7} {'input':>8} {'cached':>8} {'output':>7} {'seconds':>8} {'cost':>9}")
    for record in usage:
        cost = cost_of(record)
        total_cost += cost
        if record["step"] == "worker":
            worker_seconds += record["seconds"]
        print(f"{record['step']:7} {record['input_tokens']:>8} {record['cached_tokens']:>8} "
              f"{record['output_tokens']:>7} {record['seconds']:>8} ${cost:>8.4f}")

    print(f"\nTotal cost ${total_cost:.4f}")
    # if the workers' seconds add up to more than the wall time, they ran at the same time
    print(f"Wall time {wall_seconds:.1f}s, workers' seconds added up {worker_seconds:.1f}s")
