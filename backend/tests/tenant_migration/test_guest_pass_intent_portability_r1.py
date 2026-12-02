"""R1: private guest-pass replay intent has a complete, remapped portable contract."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from apps.audit.models import AuditLog
from apps.data_export.classification_guest_passes import FIELDS as GUEST_FIELDS, intent_user_edges
from apps.data_export.datasets import DATASETS
from apps.data_export.fields import FIELDS
from apps.data_export.guards import validate_model_and_field_coverage, validate_semantic_references
from apps.data_export.references import SEMANTIC_REFERENCES
from apps.data_export.runner import _collect_user_ids
from apps.data_export.subject_archive import project_subject_row
from apps.data_export.types import Fidelity, Omitted, SemanticUserRef
from apps.makerspaces import guest_pass_day, guest_pass_issue
from apps.makerspaces.models import GuestPass
from apps.tenant_migration.semantic_remap import remap_semantic_references
from apps.tenant_migration.tenant_dump_catalog import (
    CATALOG_SCHEMA_SHA256, FIELD_POLICIES, schema_digest, validate_catalog,
)
from apps.tenant_migration.tenant_dump_field_snapshot import FIRST_PARTY_FIELD_NAMES
from apps.tenant_migration.tenant_dump_types import AuthorityDisposition
from apps.tenant_migration.tenant_dump_user_closure import SEMANTIC_USER_REWRITE_HANDLERS
from tests.makerspaces.test_guest_passes import _product, _space, _sponsor
from tests.makerspaces.test_membership_j1 import manager, user

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenant_migration, pytest.mark.area_membership]
LABEL = "makerspaces.GuestPass"


def test_guest_pass_field_reference_and_authority_guards_are_complete():
    validate_model_and_field_coverage()
    validate_semantic_references()
    validate_catalog()
    assert schema_digest() == CATALOG_SCHEMA_SHA256
    names = {field.name for field in GuestPass._meta.get_fields() if field.concrete or field.many_to_many}
    assert set(GUEST_FIELDS[LABEL].split()) == FIRST_PARTY_FIELD_NAMES[LABEL] == names
    assert FIELD_POLICIES[(LABEL, "issuing_intent")].dispositions == (AuthorityDisposition.PRESERVE,)
    assert isinstance(FIELDS[(Fidelity.REDACTED, LABEL, "issuing_intent")], Omitted)
    for fidelity in Fidelity:
        decisions = SEMANTIC_REFERENCES[(fidelity, LABEL, "json:issuing_intent")]
        assert len(decisions) == 1
        assert isinstance(decisions[0], SemanticUserRef)
        assert decisions[0].included is (fidelity is Fidelity.PORTABLE)


@pytest.mark.parametrize("operation", ["staff", "sale"])
def test_remapped_guest_pass_replays_with_target_identities_and_no_new_audit(operation):
    source_space, target_space = _space("intent-source"), _space("intent-target")
    source_actor, target_actor = manager(source_space, "source-actor"), manager(target_space, "target-actor")
    source_holder, target_holder = user("source-holder"), user("target-holder")
    source_sponsor, target_sponsor = _sponsor(source_space, "source-sponsor"), _sponsor(target_space, "target-sponsor")
    source_product, target_product = _product(source_space, "0"), _product(target_space, "0")
    operation_id = "portable-r1"
    if operation == "sale":
        original, payment = guest_pass_day.sell_day_pass(
            source_actor, source_space, source_holder, source_product, operation_id=operation_id)
        assert payment is None
    else:
        original, created = guest_pass_issue.issue_staff_pass(
            source_actor, source_space, source_holder, sponsor=source_sponsor, operation_id=operation_id)
        assert created is True
    mapping = {
        ("accounts.User", source_actor.pk): target_actor.pk,
        ("accounts.User", source_holder.pk): target_holder.pk,
        ("accounts.User", source_sponsor.pk): target_sponsor.pk,
        ("makerspaces.DayPassProduct", source_product.pk): target_product.pk,
    }
    mapped_calls = []

    def lookup(model, value):
        edge = model._meta.label, value
        mapped_calls.append(edge)
        return mapping[edge]

    source = {"id": original.pk, "issuing_intent": deepcopy(original.issuing_intent)}
    row = deepcopy(source)
    assert remap_semantic_references(LABEL, source, row, SimpleNamespace(lookup=lookup), None) is True
    expected_calls = [("accounts.User", source_actor.pk), ("accounts.User", source_holder.pk)]
    expected_calls.append(("accounts.User", source_sponsor.pk) if operation == "staff" else (
        "makerspaces.DayPassProduct", source_product.pk))
    assert mapped_calls == expected_calls
    assert source["issuing_intent"] == original.issuing_intent
    assert row["issuing_intent"]["operation"] == operation
    assert row["issuing_intent"]["day"] is None
    imported = GuestPass.objects.create(
        makerspace=target_space, holder=target_holder, issued_by=target_actor,
        sponsor=target_sponsor if operation == "staff" else None,
        sponsor_membership=target_sponsor.makerspace_memberships.get(makerspace=target_space) if operation == "staff" else None,
        product=target_product if operation == "sale" else None,
        kind=original.kind, status=original.status, entitlements=original.entitlements,
        valid_from=original.valid_from, valid_until=original.valid_until, pass_date=original.pass_date,
        operation_id=operation_id, issuing_intent=row["issuing_intent"],
    )
    portable = DATASETS[(Fidelity.PORTABLE, "members/guest_passes.csv")]
    closure = set()
    assert _collect_user_ids(portable, [imported], closure) == set()
    assert closure == {target_actor.pk, target_holder.pk} | ({target_sponsor.pk} if operation == "staff" else set())
    handler = SEMANTIC_USER_REWRITE_HANDLERS[(LABEL, "json:issuing_intent")]
    assert handler(row) == intent_user_edges(row)
    assert "issuing_intent" not in project_subject_row(portable, imported, target_holder.pk)
    audits = tuple(AuditLog.objects.values_list("pk", flat=True))
    if operation == "sale":
        replay, payment = guest_pass_day.sell_day_pass(
            target_actor, target_space, target_holder, target_product, operation_id=operation_id)
        assert payment is None
    else:
        replay, created = guest_pass_issue.issue_staff_pass(
            target_actor, target_space, target_holder, sponsor=target_sponsor, operation_id=operation_id)
        assert created is False
    assert replay.pk == imported.pk
    assert GuestPass.objects.filter(makerspace=target_space, operation_id=operation_id).count() == 1
    assert tuple(AuditLog.objects.values_list("pk", flat=True)) == audits


def test_intent_remapping_preserves_day_and_operation_and_maps_all_four_id_slots():
    intent = {"actor_id": 11, "holder_id": 12, "sponsor_id": 13, "product_id": 14,
              "operation": "sale", "day": "2026-11-16"}
    calls = []

    def lookup(model, value):
        calls.append((model._meta.label, value))
        return value + 100

    source = {"issuing_intent": intent}
    row = deepcopy(source)
    assert remap_semantic_references(LABEL, source, row, SimpleNamespace(lookup=lookup), None) is True
    assert calls == [("accounts.User", 11), ("accounts.User", 12), ("accounts.User", 13),
                     ("makerspaces.DayPassProduct", 14)]
    assert row["issuing_intent"] == {**intent, "actor_id": 111, "holder_id": 112,
                                    "sponsor_id": 113, "product_id": 114}
    assert source["issuing_intent"] == intent


@pytest.mark.parametrize("intent", [None, [], {"actor_id": True}, {"holder_id": "12"}, {"product_id": -1}])
def test_invalid_intent_ids_fail_closed_before_remapping(intent):
    from apps.tenant_migration.tenant_dump_errors import TenantDumpClosureRefused

    handler = SEMANTIC_USER_REWRITE_HANDLERS[(LABEL, "json:issuing_intent")]
    with pytest.raises(TenantDumpClosureRefused) as error:
        handler({"issuing_intent": intent})
    assert error.value.reason_code == "semantic_user_reference_invalid"
