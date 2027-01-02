"""MACH-FINISH: drive a signed adapter route BY URL NAME (the parity suites use relative paths a citation scan cannot follow)."""
import json

from django.urls import reverse


def call(case, name, args=(), body=None, method="POST", sim=None):
    """One signed adapter request to ``reverse(name, args)``. POST sends ``{}`` when no body is given, like ``SimAdapter.post``."""
    sim = sim or case["sim"]
    target = reverse(name, args=list(args))
    if body is not None or method == "POST":
        raw = json.dumps({} if body is None else body, separators=(",", ":")).encode()
    else:
        raw = b""
    headers = sim._headers(target, raw, method=method)
    return sim.client.generic(method, target, raw, content_type="application/json", **headers)
