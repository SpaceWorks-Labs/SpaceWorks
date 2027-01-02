"""A read that leaves an audit row holds the space first, and a closed space writes none. No database.

A certificate download still works while the space is copied: the platform's log keeps its row.
"""
from unittest.mock import create_autospec
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest
from rest_framework.exceptions import NotFound

from apps.core import closing_receipt
from apps.events import approval_digest, tasks_assets, views_staff_lists
from apps.events.certificates import holder
from apps.events.judging import views_e_b4
from apps.space_controls.errors import SpaceSuspended
from apps.tenant_migration import gate_runtime
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed

SPACE = NS(pk=7)
EVENT = NS(pk=3, makerspace_id=7, makerspace=SPACE)


@pytest.fixture
def steps(monkeypatch):
    state = NS(refusal=None, taken=[], spaces=[])

    def lock(ids, *, role, **_):
        assert role == "write" and ids in ((7,), 7)
        if state.refusal:
            raise state.refusal
        state.taken.append("lock")
        return SPACE

    monkeypatch.setattr(gate_runtime, "tenant_write", lambda pk: nullcontext())
    monkeypatch.setattr(closing_receipt.transaction, "atomic", nullcontext)
    monkeypatch.setattr(closing_receipt, "lock_makerspace_rows",
                        lambda ids, *, role, no_key: NS(get=lambda: lock(ids, role=role)))
    monkeypatch.setattr(holder, "record", lambda *args, makerspace, **kwargs: (
        state.taken.append("audit"), state.spaces.append(makerspace)))
    for module in (views_staff_lists, views_e_b4):
        monkeypatch.setattr(module, "lock_makerspaces", lock)
    monkeypatch.setattr(approval_digest, "lock_makerspace", lock)
    for module, name in ((views_staff_lists, "record"), (approval_digest, "record"), (views_e_b4, "audit")):
        monkeypatch.setattr(module, name, lambda *args, **kwargs: state.taken.append("audit"))
    return state


def certificate(monkeypatch):
    holder.record_png(NS(event=EVENT, revision=1), actor=None)


def share_image(monkeypatch):
    holder.record_share_image(NS(event=EVENT, revision=1), actor=None)


def staff_list(monkeypatch):
    from apps.events import staff_list_stream
    spec = NS(pii=(), key="teams", permission="manage_hackathon", columns=["name"], extra_columns=None)
    monkeypatch.setattr(views_staff_lists, "resolve", lambda *args: (EVENT, spec, lambda event, params: [], {}))
    monkeypatch.setattr(staff_list_stream, "admitted_batches", create_autospec(staff_list_stream.admitted_batches, side_effect=lambda *args: iter(())))
    views_staff_lists.EventStaffListExport().get(NS(user=None), 3, "teams")


def scores(monkeypatch):
    from apps.accounts import pii_presentation
    from apps.events import unit_scope
    monkeypatch.setattr(views_e_b4, "admin_event", lambda *args: EVENT)
    monkeypatch.setattr(views_e_b4, "require_capability", lambda *args: None)
    monkeypatch.setattr(views_e_b4.exports, "scores_columns", lambda *args: ["rank"])
    monkeypatch.setattr(views_e_b4.exports, "scores_rows", lambda *args, **kwargs: [])
    monkeypatch.setattr(pii_presentation, "pii_visible", lambda *args, **_more: True)
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda *args: None)
    views_e_b4.ScoresExport().get(NS(user=None, query_params={}), 3)


@pytest.mark.parametrize("download", [certificate, share_image, staff_list, scores])
def test_a_download_is_recorded_while_the_space_is_held(steps, monkeypatch, download):
    download(monkeypatch)
    assert steps.taken == ["lock", "audit"]


@pytest.mark.parametrize("download", [certificate, share_image])
@pytest.mark.parametrize("refusal,kept_by", [(None, SPACE), (SourceMigrationGateClosed("copying"), None)])
def test_a_certificate_download_works_while_the_space_is_copied(steps, monkeypatch, download, refusal, kept_by):
    steps.refusal = refusal
    download(monkeypatch)
    assert steps.spaces == [kept_by]


@pytest.mark.parametrize("download", [staff_list, scores])
def test_a_space_that_takes_no_rows_gets_none(steps, monkeypatch, download):
    steps.refusal = SourceMigrationGateClosed("copying")
    with pytest.raises(SourceMigrationGateClosed):
        download(monkeypatch)
    assert steps.taken == []


@pytest.mark.parametrize("refusal", [None, NotFound(), SpaceSuspended(), SourceMigrationGateClosed("copying")])
def test_a_deadline_waits_for_the_space_and_an_archived_one_still_gets_it(monkeypatch, refusal):
    def lock(ids, *, role, archived_cleanup, pii_tenants):
        assert (ids, role, archived_cleanup, pii_tenants) == ((7,), "write", (7,), ())
        if refusal:
            raise refusal
        return [SPACE]

    monkeypatch.setattr(tasks_assets, "lock_makerspace_rows", lock)
    assert tasks_assets._takes_rows(7) is (refusal is None)


def test_the_digest_takes_the_space_again_for_its_audit_row(steps, monkeypatch):
    from apps.events import models, notice_admission
    from apps.integrations.models_contract import NotificationEnvelope
    nobody = NS(filter=lambda **_: NS(exists=lambda: False, first=lambda: EVENT))
    for module, name, value in (
        (approval_digest, "module_enabled", lambda *args: True), (approval_digest, "feature_enabled", lambda *args: True),
        (approval_digest, "waiting", lambda *args: [{"event_id": 3, "count": 2}]),
        (approval_digest, "_recipients", lambda *args: [(NS(pk=5), "staff", [{"event_id": 3, "count": 2}])]),
        (notice_admission, "run_admitted", lambda event, deliver: steps.taken.append("send") or True),
        (NotificationEnvelope, "objects", nobody), (models.Event, "objects", nobody),
    ):
        monkeypatch.setattr(module, name, value)
    assert approval_digest.send_for_space(SPACE) == 1
    assert steps.taken == ["lock", "send", "lock", "audit"]
