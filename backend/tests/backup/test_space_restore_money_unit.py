"""Every money table is kept live or rolled back on purpose; a missing dataset is not "no rows" (B16 F2, F3)."""
import json

import pytest
from django.apps import apps
from django.db import models

from apps.backup import space_restore_graph as graph
from apps.backup import space_restore_money as money
from apps.backup import space_restore_plan as plan
from apps.backup.slice_rows import SLICE_ROW_SPECS

MONEY_APPS = {"payments", "shop", *money.ROLLED_BACK_MONEY_APPS}


def test_every_money_model_is_classified_exactly_once():
    kept, parents, back = set(money.MONEY_RECORDS), set(money.MONEY_PARENTS), set(money.ROLLED_BACK_MONEY)
    archived = {label for label in SLICE_ROW_SPECS if label.split(".")[0] in MONEY_APPS}
    by_app = {label for label in archived if label.split(".")[0] in money.ROLLED_BACK_MONEY_APPS}
    undecided = archived - kept - parents - back - by_app
    assert not undecided, f"decide in space_restore_money.py whether a restore keeps these: {sorted(undecided)}"
    assert (kept | parents | back) <= archived  # no stale names
    assert not (kept & parents or kept & back or parents & back)
    assert all((*money.ROLLED_BACK_MONEY.values(), *money.ROLLED_BACK_MONEY_APPS.values()))
    assert set(plan.KEPT_LIVE) - kept - parents - set(money.SUBJECT_RECORDS) == {
        "evidence.EvidencePhoto", "evidence.EvidenceObjectRetentionState"}
    assert (kept | parents) <= set(plan.KEPT_LIVE) and not (kept | parents) & set(plan.restorable_labels())
    assert (back | by_app) <= set(plan.restorable_labels())


def test_every_kept_record_names_the_date_the_preview_lists_it_by():
    for label, made_at in money.MONEY_RECORDS.items():
        fields = apps.get_model(label)._meta
        if made_at:
            assert isinstance(fields.get_field(made_at), models.DateTimeField), label
        else:
            assert not {"created_at", "recorded_at", "opened_at"} & {f.name for f in fields.concrete_fields}, label


def test_a_kept_record_needs_no_row_that_rolls_back():
    restorable = set(plan.restorable_labels())
    needs = {f"{label}.{field.name}" for label in plan.KEPT_LIVE for field in apps.get_model(label)._meta.concrete_fields
             if field.is_relation and field.related_model._meta.label in restorable
             and field.remote_field.on_delete is not models.SET_NULL}
    # A variant sold from the space's own stock loses the link when that stock item is newer
    # than the backup; a waiver or a ticket order leaves together with its loan or event.
    needs = {name for name in needs if name.rsplit(".", 1)[0] not in money.LEAVES_WITH_PARENT}
    assert needs == {".".join(link) for link in money.CLEARED_LINKS} == {"shop.ShopVariant.linked_product"}


@pytest.mark.parametrize("label, field, deleted, nulled, blocked", [
    ("payments.LedgerEntry", "event", 0, 1, 0),
    ("shop.ShopOrder", "pickup_event", 0, 1, 0),
    ("payments.LoanFeeWaiver", "request", 1, 0, 0),
    ("shop.ShopVariant", "linked_product", 0, 1, 0),
])
def test_what_happens_to_a_kept_record_whose_reference_goes(monkeypatch, label, field, deleted, nulled, blocked):
    monkeypatch.setattr(graph, "foreign_pks", lambda *_args: set())
    outcome = graph.GraphOutcome()
    model = apps.get_model(label)
    cascaded = graph._resolve_rows(1, model, model._meta.get_field(field), [5], outcome,
                                   frozenset(plan.restorable_labels()), apply=False)
    assert (len(cascaded), sum(outcome.summary()["references_cleared"].values()), len(outcome.blocked)) == (deleted, nulled, blocked)


def test_rows_of_a_type_the_backup_lacks_follow_the_ordinary_delete_rules(monkeypatch):
    monkeypatch.setattr(graph, "foreign_pks", lambda *_args: set())
    model = apps.get_model("events.EventRegistration")
    event = model._meta.get_field("event")
    everything = frozenset(plan.restorable_labels())
    outcome = graph.GraphOutcome()
    assert graph._resolve_rows(1, model, event, [5], outcome, everything, apply=False) == []
    kept_type = everything - {"events.EventRegistration"}
    assert graph._resolve_rows(1, model, event, [5], outcome, kept_type, apply=False) == [5]


def test_a_missing_dataset_file_is_not_an_empty_dataset(tmp_path):
    (tmp_path / "tenant").mkdir()
    (tmp_path / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}), encoding="utf-8")
    (tmp_path / "tenant" / plan.file_name("events.Event")).write_text("[]", encoding="utf-8")
    archive = plan.SpaceArchive(tmp_path)
    assert archive.carries("events.Event") and not archive.carries("events.EventRegistration")
    assert archive.rows("events.Event") == archive.rows("events.EventRegistration") == []
    assert archive.replaced_labels() == ("events.Event",)
