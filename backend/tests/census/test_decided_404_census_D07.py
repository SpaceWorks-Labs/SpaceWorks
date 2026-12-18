"""Decision 717: a `decided_404` row is only legitimate when docs/INVARIANTS.md itself decides the 404 (static + engine)."""
from pathlib import Path

import pytest

pytestmark = [pytest.mark.area_auth, pytest.mark.area_tenancy]
INVARIANTS = Path(__file__).resolve().parents[3] / "docs" / "INVARIANTS.md"
REVIEWED_DECIDED_404 = {("apps.admin_api.views_machine_access.MachineAccessRevokeView", "POST"),
                        ("apps.card_designs.views_verify_staff.CardVerificationStaffView", "GET")}  # round 9 lane A


def _sections():
    sections, title = {}, None
    for line in INVARIANTS.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            title = line[3:].strip()
            sections[title] = []
        elif title is not None:
            sections[title].append(line)
    return {name: " ".join(" ".join(lines).split()) for name, lines in sections.items()}


def test_every_decided_404_row_quotes_a_rule_that_invariants_really_states():
    from tests.census.role_contracts_r5_census_D07 import CITATIONS
    sections = _sections()
    # A new decided_404 row is a conscious, reviewed edit here: it is never a quiet way to skip a 593 (403) case.
    assert set(CITATIONS) == REVIEWED_DECIDED_404, set(CITATIONS) ^ REVIEWED_DECIDED_404
    for key, (section, quote) in CITATIONS.items():
        assert len(section) >= 12 and len(quote.split()) >= 6, ("citation too thin to identify a rule", key)
        body = next((text for name, text in sections.items() if name.startswith(section)), None)
        assert body is not None, ("INVARIANTS has no section", section, key)
        assert " ".join(quote.split()) in body, ("quoted rule is not in that section", section, quote, key)
        assert "404" in quote, ("a decided_404 citation must quote the rule that answers 404", key)


def test_the_decided_404_kind_is_hidden_for_standing_without_the_action_and_admitted_with_it():
    from tests.census.adapters.d07_authority import ADMITTED, DECIDED_404, HIDDEN, REFUSED, satisfied, verdict
    clauses = frozenset({(DECIDED_404, frozenset({"manage_machines"}))})
    assert verdict(clauses, "x", frozenset({"manage_machines"})) == ADMITTED
    assert verdict(clauses, "x", frozenset({"view_audit"})) == HIDDEN
    assert verdict(clauses, "member", frozenset()) == REFUSED  # no staff action at all keeps 403 (494)
    both = clauses | {("all", frozenset({"edit_inventory"}))}
    assert verdict(both, "x", frozenset({"edit_inventory"})) == HIDDEN  # the 404 tier is decided first
    assert satisfied((DECIDED_404, frozenset({"manage_machines"})), frozenset({("all", frozenset({"manage_machines"}))}))
    assert not satisfied((DECIDED_404, frozenset({"manage_machines"})), frozenset())
