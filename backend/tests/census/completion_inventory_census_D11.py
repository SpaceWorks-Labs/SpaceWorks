"""Exact named remainder and per-family before/after contract inventories.

These are coverage gaps, never product exemptions. A family reason is attached
to each full mount identity so a truncated assertion cannot lose the work list.
"""
from collections import Counter

from tests.census.completion_contracts_census_D11 import BY_OWNER, FAMILY_GAPS, route_identity


def family(route):
    contract = BY_OWNER.get((route.owner, route.method))
    if contract is not None:
        return contract.family
    if route.template.lstrip("^/").startswith("control/"):
        return "django_control_forms"
    if not route.declared:
        return "undeclared_function_protocols"
    parts = route.owner.split(".")
    return parts[1] if parts[0] == "apps" else "non_product_protocols"


def reason(route):
    exact = FAMILY_GAPS.get((route.owner, route.method))
    if exact:
        return exact
    group = family(route)
    if group == "django_control_forms":
        return "Needs admitted platform MFA/session, real CSRF form and reviewed command/audit/effect contract."
    if group == "undeclared_function_protocols":
        return "Needs real method classification and admitted form/proof protocol; a 405 or auth refusal is not a write success."
    requirements = {
        "hardware_requests": "Needs workflow-built loan state, scoped scans/evidence and complete child audit actions.",
        "payments": "Needs frozen charge/receipt state and exact ledger, entitlement and money audit expectations.",
        "payments_rail": "Needs provider-proven payment state and signed protocol inputs with exact ledger/audit effects.",
        "events": "Needs the D09/D02 programme world plus this command's reviewed state/version/effect/audit oracle.",
        "accounts": "Needs the real account/session/MFA proof and a reviewed refusal with its decided audit policy.",
        "tenant_migration": "Needs real gates, reviewed signed artifact/acknowledgement and exact authority/audit effects.",
        "backup": "Needs a real archive/recovery manifest and admitted command contract; no provider-shaped placeholders.",
        "devices": "Needs attested device/binding state and the command's exact durable result/audit contract.",
        "notifications": "Needs addressed outbox state, provider proof where required and the full delivery/audit contract.",
    }
    return requirements.get(group, "Needs a reviewed success status, service-built subject, exact effect/audit and typed silent refusal.")


def inventory(live, legacy, completed, *, generated=frozenset(), generated_gaps=None):
    generated_gaps = generated_gaps or {}
    counts, gaps = {}, []
    for route in live:
        group = family(route)
        row = counts.setdefault(group, {"mounts": 0, "before_contracts": 0, "added_contracts": 0,
                                        "after_contracts": 0, "round2_contracts": 0, "named_gaps": 0})
        row["mounts"] += 1
        old, new = route.key in legacy, route_identity(route) in completed
        round2 = route_identity(route) in generated
        assert not (old and new), (route.identity, "Duplicate old/completion ownership")
        assert not (round2 and (old or new)), (route.identity, "Duplicate generated ownership")
        row["before_contracts"] += int(old)
        row["added_contracts"] += int(new)
        row["round2_contracts"] += int(round2)
        row["after_contracts"] += int(old or new or round2)
        row["named_gaps"] += int(not (old or new or round2))
        if not (old or new or round2):
            gaps.append({"mount": route.identity, "family": group,
                         "reason": reason(route) if (route.owner, route.method) in FAMILY_GAPS else
                         generated_gaps.get(route_identity(route), reason(route))})
    assert sum(row["mounts"] for row in counts.values()) == len(live)
    assert sum(row["named_gaps"] for row in counts.values()) == len(gaps)
    assert Counter(gap["family"] for gap in gaps) == Counter(
        {key: row["named_gaps"] for key, row in counts.items() if row["named_gaps"]})
    assert all(gap["reason"].strip() and "\n" not in gap["reason"] for gap in gaps)
    return counts, gaps
