"""CENSUS-D15-3: every state-changing writer has ONE reviewed disposition, derived by family and guarded both ways.

Classes: notify (producer + catalogue event key + cited behavioural test), audit_only_decision (decision number),
audit_only_module (module rule M1-M6, proposed decision 620), internal (derived one-line reason) and the exact
pinned remainders (events lane, three named non-events writers, event keys with no found proof).
"""
import ast
import json
from collections import Counter

import pytest

from tests.census import engine_dispositions_census_D15 as engine
from tests.census.cited_proofs_cx9_recon import assert_cited, source_of
from tests.census.families_audit_only_census_D15 import RULES as AUDIT_ONLY
from tests.census.families_decisions_census_D15 import RULES as DECISIONS
from tests.census.families_internal_census_D15 import RULES as INTERNAL
from tests.census.families_notify_census_D15 import RULES as DECLARED
from tests.census.pins_events_census_D15 import PINS as EVENTS_PINS
from tests.census.pins_named_census_D15 import PINS as NAMED_PINS, UNPROVED_EVENTS
from tests.census.test_notifications_census_D15_source import inventory
from tests.census.test_notifications_census_D15_transitions import TRANSITIONS

pytestmark = pytest.mark.area_notifications
TABLES = {"transitions": TRANSITIONS, "decisions": DECISIONS, "declared": DECLARED, "internal": INTERNAL,
          "audit_only": AUDIT_ONLY, "named_pins": NAMED_PINS, "events_pins": EVENTS_PINS}


@pytest.fixture(scope="module")
def result():
    return engine.classify(TABLES)


def test_every_writer_has_exactly_one_disposition_and_nothing_is_unclassified(result):
    writers = set(inventory()["writers"])
    assert set(result) == writers
    unclassified = sorted(ident for ident, row in result.items() if row[0] == "unclassified")
    assert not unclassified, {"unclassified_writers": unclassified}
    assert {row[0] for row in result.values()} <= set(engine.CLASSES)


def test_every_family_rule_is_the_first_match_of_a_writer_so_stale_rules_fail(result):
    used = Counter(row[1] for row in result.values())
    declared_ids = {rule[0] for rules in (DECISIONS, DECLARED, INTERNAL, AUDIT_ONLY) for rule in rules}
    assert len(declared_ids) == sum(len(rules) for rules in (DECISIONS, DECLARED, INTERNAL, AUDIT_ONLY)), "duplicate family id"
    assert not {rid for rid in declared_ids if not used[rid]}, "rules that classify no writer"


def test_pins_are_exact_in_both_directions(result):
    events = {ident for ident, row in result.items() if row[0] == "pinned_events"}
    assert events == set(EVENTS_PINS), {"unpinned": sorted(events - EVENTS_PINS), "stale": sorted(set(EVENTS_PINS) - events)}
    assert all(ident.startswith("apps/events/") for ident in EVENTS_PINS)
    named = {ident for ident, row in result.items() if row[0] == "pinned_named"}
    assert named == set(NAMED_PINS)
    assert all(reason.strip() for reason in NAMED_PINS.values())


def test_a_new_or_removed_writer_and_a_stale_rule_are_refused(result):
    fake = "apps/zz_new_app/new_module.py::new_writer"
    assert engine._one(fake, TABLES)[0] == "unclassified"
    assert fake not in result
    fewer = {**TABLES, "audit_only": AUDIT_ONLY[:-1], "internal": ()}
    assert any(row[0] == "unclassified" for row in engine.classify(fewer).values())
    stale = {**TABLES, "internal": (*INTERNAL, ("stale-family", r"^apps/does_not_exist/", "x"))}
    assert engine.classify(stale) == result  # a stale rule changes nothing ...
    used = {row[1] for row in result.values()}
    assert "stale-family" not in used  # ... and is exactly what the first-match test above refuses


def test_every_notify_row_names_its_producer_and_its_catalogue_keys_or_citation(result):
    data = inventory()
    identities = {entry[0] for entry in data["functions"].values()}
    for ident, (cls, family, detail) in result.items():
        if cls != "notify":
            continue
        if family == "direct":
            assert detail["events"] and detail["producers"], ident
            assert set(detail["producers"]) <= set(data["sites"]), ident
        elif family == "via-entrypoint":
            assert detail["events"] and detail["callers"], ident
            assert set(detail["callers"]) <= identities, ident
        elif family == "reviewed-transition":
            assert detail["citation"], ident
        else:
            assert detail["events"] and detail["citation"] and detail["reason"], ident


def test_writers_not_classified_notify_do_not_own_a_transport_call(result):
    sites = set(inventory()["sites"])
    silent = {ident for ident, row in result.items() if row[0] != "notify" and ident in sites}
    # A writer that itself calls a transport sink must notify, or be a named pin / internal pipeline row.
    allowed = {ident for ident, row in result.items() if row[0] in {"pinned_named", "pinned_events"}}
    pipeline = {ident for ident in silent if result[ident][1] in {"integration-pipeline", "notification-pipeline",
        "protocol-proof-mail", "account-lifecycle-machinery", "tenant-migration", "backup"}}
    assert silent <= allowed | pipeline, sorted(silent - allowed - pipeline)


def test_decision_and_module_rule_rows_carry_a_decision_or_module_rule_and_reason(result):
    for ident, (cls, family, detail) in result.items():
        if cls == "audit_only_decision":
            assert isinstance(detail["decision"], int) and detail["decision"] in {605, 606, 608, 612, 620}, ident
        if cls == "audit_only_module":
            assert detail["rule"] in {f"M{n}" for n in range(1, 7)} and detail["reason"].strip(), ident
        if cls == "internal":
            assert len(detail["reason"].strip()) > 20, ident


def test_declared_notify_citations_keep_their_behavioural_assertions():
    for family, _, _, events, (citation, *oracles) in DECLARED:
        assert events, family
        assert_cited(citation, *oracles)


def test_every_reached_event_key_has_a_cited_proof_or_is_an_exact_named_pin(result):
    reached = {event for _, family, detail in result.values() if family in {"direct", "via-entrypoint"}
               for event in detail["events"]}
    proofs = engine.proofs()["proofs"]
    unproved = {event for event in reached if event not in proofs}
    assert unproved == set(UNPROVED_EVENTS), {"newly_unproved": sorted(unproved - UNPROVED_EVENTS),
                                              "now_proved_remove_pin": sorted(set(UNPROVED_EVENTS) - unproved)}
    assert not set(proofs) & set(UNPROVED_EVENTS)


def test_cited_event_proofs_still_quote_their_key_and_assert():
    for event, rows in engine.proofs()["proofs"].items():
        assert rows, event
        for row in rows:
            body = source_of(row["citation"])
            assert f'"{event}"' in body or f"'{event}'" in body, (event, row["citation"])
            assert any(isinstance(node, ast.Assert) for node in ast.walk(ast.parse(_dedent(body)))), row["citation"]


def _dedent(source):
    import textwrap
    return textwrap.dedent(source)


def test_proof_manifest_keys_are_catalogue_keys():
    names = engine.event_names()
    assert set(engine.proofs()["proofs"]) <= names
    assert set(UNPROVED_EVENTS) <= names
    json.dumps(engine.proofs())  # stays plain JSON
