"""The 2,048-level corpus is valid JSON, not a specified product depth limit."""
import json


def decoder_accepts(body):
    """Observe interpreter capacity, never the response being tested.

    JSONParser delegates valid JSON to Python's decoder; no product max-depth
    contract exists. If the interpreter refuses it, the HTTP/parser oracle still
    requires a typed refusal. Never raise the interpreter limit to hide a failure.
    """
    try:
        json.loads(body)
    except RecursionError:
        return False
    return True
