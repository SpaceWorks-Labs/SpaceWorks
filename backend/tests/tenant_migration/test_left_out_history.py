"""History that names a record which stays behind never stops a move: the entry keeps the old number as text.

The first half needs no database and covers every model history can name. The moves run without PostgreSQL too.
"""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.utils import timezone

from apps.apiclients.scope_registry import PUBLIC_READ
from apps.audit.services import record
from apps.tenant_migration import identity_resolution, materialization_rows, row_dispositions, soft_references
from apps.tenant_migration.audit_references import AuditReferenceDisposition
from apps.tenant_migration.insertion_errors import ImportVerificationError, PrimaryKeyMapUnavailable
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.references import AUDIT_TARGET_DISPOSITIONS
from apps.tenant_migration.row_dispositions import ImportAccounting, preallocate_model
from apps.tenant_migration.semantic_remap import remap_semantic_references
from apps.tenant_migration.verification_semantic import _verify_semantic_row
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.collecting_import import stand_in
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401 - fixture
from tests.tenant_migration.test_soft_references import PkMap, _references

AUDIT = "audit.AuditLog"
SPACE = "makerspaces.Makerspace"  # the one record every move has
NAMED_BY_HISTORY = sorted(target.target_model_label for target in AUDIT_TARGET_DISPOSITIONS.values()
                          if target.disposition is AuditReferenceDisposition.REMAP)


def _entry(label):
    return {"id": "5", "actor_id": None, "action": "thing.created", "meta": {}, "target_type": label.lower(),
            "target_id": "70"}


def _arrives(label, references, pk_map):
    """The entry as it is stored here, after the import has checked it itself."""
    source = _entry(label)
    row = {**source, "meta": {}}
    references.unresolved_audit_meta_ids = 0
    assert remap_semantic_references(AUDIT, source, row, pk_map, references)
    _verify_semantic_row(AUDIT, source, row, pk_map, references)
    return row


def _kept_as_text(label, references):
    row = _arrives(label, references, PkMap({}))
    assert soft_references.report(references) == [{"record": AUDIT, "deleted_record": label, "count": 1}]
    return row["target_id"] == "" and row["meta"] == {
        "source_target_provenance": {"id": "source:70", "model": label}}


def test_history_about_a_record_the_archive_does_not_hold_keeps_its_number_as_text():
    assert len(NAMED_BY_HISTORY) > 300
    assert [label for label in NAMED_BY_HISTORY if not _kept_as_text(label, _references())] == []


@pytest.mark.parametrize("decision", ["drop", "resolve", "no membership"])
def test_history_about_a_record_the_import_leaves_out_keeps_its_number_as_text(monkeypatch, decision):
    """Whatever the reason, and for a model that is added tomorrow too: this is the step that gives out numbers."""
    membership = identity_resolution.ImportIdentityDecision.MembershipDisposition
    answer = membership.NO_MEMBERSHIP if decision == "no membership" else membership.IMPORT_MEMBERSHIP
    monkeypatch.setattr(identity_resolution, "decision_for_source_user", lambda *_args: SimpleNamespace(
        membership_disposition=answer, MembershipDisposition=membership))
    monkeypatch.setattr(row_dispositions, "row_disposition", lambda *_args: decision)
    monkeypatch.setattr(row_dispositions, "_seeded_target_pk", lambda *_args: None)
    monkeypatch.setattr(row_dispositions, "collect_document_people", lambda *_args: None)
    labels = ["makerspaces.MakerspaceMembership"] if decision == "no membership" else [
        label for label in NAMED_BY_HISTORY if label != SPACE]
    lost = []
    for label in labels:
        model, references, accounting = apps.get_model(label), _references([(label, 70)]), ImportAccounting()
        archived = {model._meta.pk.attname: "70", "user_id": "9"}
        references.archive.rows = references.archive.raw_rows = lambda _label, row=archived: iter([row])
        preallocate_model(model, references.archive, None, references, None, accounting, None,
                          SimpleNamespace(add_row=lambda *_args: None, flush=lambda: None))
        assert accounting.dropped == {label: 1}
        if not _kept_as_text(label, references):
            lost.append(label)
    assert lost == []


def test_a_record_that_travels_keeps_its_live_link_and_one_without_a_reason_still_stops_the_move():
    label = "inventory.InventoryProduct"
    references = _references([(label, 70)])
    row = _arrives(label, references, PkMap({(label, "70"): 3}))
    assert (row["target_id"], row["meta"]) == ("3", {})
    with pytest.raises(PrimaryKeyMapUnavailable):
        _arrives(label, references, PkMap({}))
    with pytest.raises(ImportVerificationError):
        _verify_semantic_row(AUDIT, _entry(label), {**_entry(label), "target_id": "70"}, PkMap({}), _references())


def test_every_dropped_row_is_remembered_and_history_goes_in_after_the_last_one():
    """A second place that only counts a dropped row would bring the fault back."""
    folder = Path(row_dispositions.__file__).parent
    counted = [path.name for path in folder.glob("*.py")
               for _match in re.findall(r'increment\(\s*"dropped"', path.read_text(encoding="utf-8"))]
    assert counted == ["row_dispositions.py"]
    models = [apps.get_model(label) for label in (AUDIT, "boxes.Box", "makerspaces.PublicHandle")]
    assert [model._meta.label for model in materialization_rows._history_last(models)] == [
        "boxes.Box", "makerspaces.PublicHandle", AUDIT]


def _schedule(space):
    return apps.get_model("operations.ReportSchedule").objects.create(
        makerspace=space, report_key="inventory", next_run_at=timezone.now())


def _api_client(space):
    return apps.get_model("apiclients.ApiClient").issue(label="Door", scopes=[PUBLIC_READ], makerspace=space,
                                                         allowed_origins=["https://door.example.test"])[0]


def _open_request(space):
    return apps.get_model("makerspaces.MembershipRequest").objects.create(
        makerspace=space, user=make_user(f"asks-{space.slug}"), state="requested")


CASES = {"report_schedule.created": _schedule, "api_client.created": _api_client,
         "membership.requested": _open_request}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("action", sorted(CASES))
def test_a_space_moves_with_history_about_a_record_that_stays_behind(memory_objects, monkeypatch, action):  # noqa: F811
    named = []

    def prepare(space, user, _request):
        named.append(CASES[action](space))
        record(user, action, makerspace=space, target=named[0], meta={})

    slug = action.replace(".", "-").replace("_", "-")
    with enabled_encryption(), stand_in(monkeypatch):
        user, source = make_user(slug), make_space(slug)
        with portable_import_case(source, user, prepare_source=prepare) as case:
            case.decide_walk_in(user)
            case.release_non_regenerable_identities()
            result = materialize_tenant(case.root, case.job, case.carried, batch_size=2,
                                        target_identity={"name": "Moved", "slug": f"{slug}-moved"})
    row = apps.get_model(AUDIT)._base_manager.get(makerspace_id=result.target_makerspace_id, action=action)
    assert row.target_id == ""
    assert row.meta["source_target_provenance"] == {"id": f"source:{named[0].pk}", "model": named[0]._meta.label}
