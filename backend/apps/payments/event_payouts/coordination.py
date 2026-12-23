"""G installs a retained-data adapter. Core never imports a removable workflow."""
from .errors import require

_provider = None


def install(provider):
    global _provider
    if _provider is not None and _provider is not provider:
        raise RuntimeError("Payout coordination provider already installed.")
    _provider = provider


def prepare(obligation):
    if obligation.domain_coordination_state == "detached":
        return None
    require(_provider is not None, "payout_coordination_unavailable", status=503)
    return _provider.resolve(obligation=obligation)


def pool_version(obligation):
    """The budget-pool version a cancel must echo as `expected_pool_version`; read-only, no locks.

    None when the obligation is detached or no provider is installed (line-web-02-r4 F6)."""
    if obligation.domain_coordination_state == "detached" or _provider is None:
        return None
    return _provider.pool_version(obligation=obligation)
