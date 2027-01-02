"""Stand in for a deployment's saved, probed storage contract where `presign_upload` reads it."""
from types import SimpleNamespace

from apps.storage_capabilities import presigning


def stub_contract(monkeypatch, value, *, methods=("put", "post"), **facts):
    """`value` is the contract (None: no contract configured); `methods` and `facts` are what the probe proved."""
    state = None if value is None else SimpleNamespace(facts={"presign_methods": list(methods), **facts})
    monkeypatch.setattr(presigning, "capabilities_and_state", lambda *args, **kwargs: (value, state))
