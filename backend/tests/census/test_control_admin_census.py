"""Generated control-plane admin family (decision 621) for the D09 and D11 universal guards.

One contract per ModelAdmin x URL kind, derived from the live ``admin.site`` registry and the resolver.
The D09 decoder/HTTP guards and the D11 mount accounting credit a /control/ mount only when it is in the
credited partition below; this file proves the partition is derived both ways, that every credited
ModelAdmin runs its generated contract through the real middleware, and that immutable models and
admin actions keep their invariants. Nothing here patches a gate, CSRF, MFA or permission check.
"""
import json

import pytest
from django.contrib import admin

from tests.census import control_admin_family_census as family
from tests.census.control_admin_contracts_census import immutable_tables, run_admin
from tests.census.control_admin_http_census import permissions
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401

pytestmark = [pytest.mark.area_audit, pytest.mark.area_api_contract]
UNITS = family.admin_units()
LABELS = sorted(UNITS)
# Real product defects found by this family are listed with a NEW id and a strict xfail below; empty
# until a run proves one. A defect that is not listed here fails the guard.
KNOWN_IMMUTABLE_DEFECTS = {}
# Reviewed, not defects: `access_status` is the accountability flag on the account (PRD 6.5), not a
# request-workflow state, and no service owns it - the admin_api user-access views write it the same way.
# Both actions audit (`user.access_restricted` / `user.access_restored`) and fire the card hook.
KNOWN_STATUS_ACTION_DEFECTS = {
    "accounts.User.restrict_access": "account access flag, audited; no request-workflow state",
    "accounts.User.restore_access": "account access flag, audited, re-checks the staff quota; no workflow state",
}


def registry():
    return {model._meta.label: model_admin for model, model_admin in admin.site._registry.items()}


def credited_kinds(label):
    credited = family.partition()[0]
    return {kind for kind, mounts in UNITS[label].items() if any(m.operation.key in credited for m in mounts)}


@pytest.mark.django_db
def test_registry_and_mounts_agree_both_ways_with_no_unclaimed_mount():
    assert family.drift() == {}
    assert set(UNITS) <= set(registry()), "a mount names a ModelAdmin that is not registered"
    for label, kinds in UNITS.items():
        assert set(family.STANDARD) <= set(kinds), (label, "a registered ModelAdmin lost a standard URL kind")


@pytest.mark.django_db
def test_every_control_mount_is_credited_or_a_named_gap_exactly_once():
    credited, gaps = family.partition()
    keys = {mount.operation.key for mount in family.mounts()}
    assert set(credited) | set(gaps) == keys and set(credited).isdisjoint(gaps)
    assert all(fact.strip() and "\n" not in fact for fact in gaps.values())
    assert all(mount.admin is not None and mount.kind != family.CUSTOM for mount in credited.values())


@pytest.mark.django_db
def test_credit_reaches_both_guards_through_the_same_mount_set(record_property):
    credited, gaps = family.partition()
    assert len(family.credited_identities()) == len(credited)
    assert {key for key in credited} == set(family.credited_keys())
    by_kind = {}
    for mount in family.mounts():
        row = by_kind.setdefault(mount.kind, {"mounts": 0, "credited": 0, "gaps": 0})
        row["mounts"] += 1
        row["credited" if mount.operation.key in credited else "gaps"] += 1
    totals = {"mounts": len(family.mounts()), "credited": len(credited), "gaps": len(gaps)}
    record_property("D621_control_family_by_kind", json.dumps(by_kind, sort_keys=True))
    record_property("D621_control_family_totals", json.dumps(totals, sort_keys=True))
    print("D621_COUNTS " + json.dumps(totals, sort_keys=True), flush=True)
    for kind, row in sorted(by_kind.items()):
        print("D621_KIND " + json.dumps({"kind": kind, **row}, sort_keys=True), flush=True)
    record_property("D621_control_family_named_gaps", json.dumps(
        [{"mount": key, "missing_fact": fact} for key, fact in sorted(gaps.items())]))
    assert totals["mounts"] == totals["credited"] + totals["gaps"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("label", LABELS)
def test_generated_contract_for_every_credited_model_admin(label, no_network):  # noqa: F811
    kinds = credited_kinds(label)
    with seed_context(transactional=True):
        assert run_admin(registry()[label], kinds) == label


@pytest.mark.django_db(transaction=True)
def test_immutable_models_refuse_change_and_delete_through_their_admin():
    tables = immutable_tables()
    assert tables, "the live database reports no append-only/immutable table; the discovery query drifted"
    from tests.census.control_admin_http_census import Actors
    actors = Actors()
    violations = {}
    for label, model_admin in registry().items():
        if model_admin.model._meta.db_table in tables:
            perms = permissions(model_admin, actors.root)
            if perms["change"] or perms["delete"]:
                violations[label] = {key: perms[key] for key in ("change", "delete")}
    assert set(violations) == set(KNOWN_IMMUTABLE_DEFECTS), violations


@pytest.mark.django_db
def test_admin_actions_route_through_services_and_never_mutate_status_directly():
    request, findings = family.static_request(), {}
    for label, model_admin in registry().items():
        for name, (func, _name, _description) in model_admin.get_actions(request).items():
            if name != "delete_selected":
                found = family.status_mutations(func)
                if found:
                    findings[f"{label}.{name}"] = found
    assert set(findings) == set(KNOWN_STATUS_ACTION_DEFECTS), findings


@pytest.mark.parametrize("mutation", ["site", "custom", "action"])
def test_non_derivable_mounts_stay_named_gaps_not_credit(mutation, monkeypatch):
    mounts = {m.kind: m for m in family.mounts()}
    if mutation == "site":
        mount = family.Mount(next(m.operation for m in family.mounts() if m.admin is None), None, family.SITE)
    elif mutation == "custom":
        mount = family.Mount(mounts[family.STANDARD[0]].operation, mounts[family.STANDARD[0]].admin, family.CUSTOM)
    else:
        mount = next(m for m in family.mounts() if m.kind == "changelist" and m.operation.method == "POST")
        monkeypatch.setattr(family, "custom_actions", lambda model_admin: (["publish_selected"], None))
    fact = family.static_gap(mount)
    assert fact and fact.strip() and "\n" not in fact
