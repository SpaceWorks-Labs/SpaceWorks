"""Round 16 shard 16 (decisions 760, 898): certificate resume, print-custody receipts, staged-file receipts and the combined calendar feed.

* ``certificates.tasks.resume_certificates``  a certificate stuck ``rendering`` is re-dispatched once ``render_started_at <= now - 5 min`` (inclusive)
* ``certificates.print_custody.cleanup_receipt``  a receipt is cleaned only when ``not_before <= now``, ``next_attempt_at <= now`` and its lease is free or ``lease_until <= now``; a clean run retries ``now + 6 h``
* ``certificates.print_custody.capture_purge_locked``  the custody receipt of a purged print job is due ``now + 6 min`` (the grace before the first cleanup)
* ``staged_forms.retention.register_imported_locked``  an imported file is cleaned at its own expiry, or ``now + 24 h`` when it has none
* ``calendar_feed_combined._term_end_components``  an active term ends ON the space-local calendar day of ``ends_at`` and is listed while ``ends_at >= now`` (inclusive)
* ``calendar_feed_combined._loan_due_components``  a loan's due event starts at the stored ``return_due_at`` and lasts 15 elapsed minutes
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest import mock
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r16_05_census_D04 import _certificate, _event
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make, tenants
from tests.census.round11_r8_world_census_D04 import loan
from tests.census.scenarios_census_D04 import EDGE, key

DAY, HOUR = timedelta(days=1), timedelta(hours=1)
_RECEIPT = "apps.events.certificates.print_models.BadgePrintCleanupReceipt"


def _resume(invoke, tenant, at, row):
    from apps.makerspaces.models import Makerspace
    from apps.events.certificates import tasks
    seen = []
    with (mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda source, queryset=None: [s.pk for s in Makerspace.objects.all()]),
          mock.patch.object(tasks.render_one, "delay", lambda pk: seen.append(pk))):
        invoke(limit=50)
    return set(seen)


def _cleanup(invoke, tenant, at, row):
    from apps.events.certificates import print_custody
    from contextlib import nullcontext
    with (mock.patch.object(print_custody, "shared_boundary", lambda space_id: nullcontext()),
          mock.patch.object(print_custody, "require_retention_ready", lambda space_id: None),
          mock.patch.object(print_custody.print_storage, "delete", lambda key: None),
          mock.patch.object(print_custody, "release_storage_locked", lambda *args: None)):
        return invoke(row.pk)


def _receipt(field, **extra):
    return make(_RECEIPT, field, makerspace_id_snapshot=lambda t, v: t.space.pk, event_id_snapshot=1, **extra)


def purge(invoke, case, patch):
    from apps.events.certificates.print_models import BadgePrintCleanupReceipt, BadgePrintJob, EventBadgeTemplateRevision
    end = case.bounds[1]
    tenant = tenants(mk_world(case))[0]
    for at in (end - EDGE, end, end + EDGE):
        event = _event(tenant)
        revision = fill(EventBadgeTemplateRevision, tenant.ctx, event=event, document={}, stock="a4")
        job = fill(BadgePrintJob, tenant.ctx, event=event, template_revision=revision, template={}, stock="a4", state="queued", expires_at=end,
                   size_bytes=7)
        freeze(patch, at)
        invoke([event.pk])
        row = BadgePrintCleanupReceipt.objects.get(object_key=job.object_key)
        assert row.not_before == at + timedelta(minutes=6) and row.next_attempt_at == at + timedelta(minutes=6), (case.name, at)
        assert row.size_bytes == 7 and row.makerspace_id_snapshot == tenant.space.pk, (case.name, at)


def register_imported(invoke, case, patch):
    from apps.events.staged_forms.upload_models import StageFileCleanup
    end = case.bounds[1]
    tenant = tenants(mk_world(case))[0]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        open_ended = NS(pk=uuid4().int % 10**9 + 1, event=NS(makerspace_id=tenant.space.pk), event_id=1, expires_at=None,
                        staging_key="s/" + uuid4().hex, object_key="o/" + uuid4().hex)
        fixed = NS(pk=uuid4().int % 10**9 + 1, event=NS(makerspace_id=tenant.space.pk), event_id=1, expires_at=end + DAY,
                   staging_key="s/" + uuid4().hex, object_key="o/" + uuid4().hex)
        invoke([open_ended, fixed])
        assert StageFileCleanup.objects.get(source_asset_id=open_ended.pk).not_before == at + DAY, (case.name, at)
        assert StageFileCleanup.objects.get(source_asset_id=fixed.pk).next_attempt_at == end + DAY, (case.name, at)


def term_end(invoke, case, patch):
    from apps.makerspaces.models import MembershipTerm
    start, end = case.bounds
    world = mk_world(case)
    patch.setattr("apps.makerspaces.platform.module_enabled", lambda *args, **kwargs: True)
    for at, listed in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        freeze(patch, at)
        components = invoke(world.space, world.member)
        assert bool(components) is listed, (case.name, at)
    MembershipTerm.objects.filter(pk=world.term.pk).update(ends_at=end - EDGE)
    freeze(patch, start)
    (component,) = invoke(world.space, world.member)
    assert component["dtstart"].dt == case.date and component["dtend"].dt == case.date + DAY, case.name  # the LOCAL day, not the UTC day


def loan_due(invoke, case, patch):
    end = case.bounds[1]
    own = tenants(mk_world(case))[0]
    patch.setattr("apps.makerspaces.platform.module_enabled", lambda *args, **kwargs: True)
    row = loan(own, end)
    freeze(patch, end)
    (component,) = invoke(own.space, own.member)
    assert component["dtstart"].dt == end and component["dtend"].dt == end + timedelta(minutes=15), case.name
    assert component["uid"] == f"loan-due-{row.pk}@spaceworks", case.name


_RESUME, _CLEAN = key("events.certificates.tasks", "resume_certificates"), key("events.certificates.print_custody", "cleanup_receipt")
_PURGE, _IMPORT = key("events.certificates.print_custody", "capture_purge_locked"), key("events.staged_forms.retention", "register_imported_locked")
_TERM, _LOAN = key("events.calendar_feed_combined", "_term_end_components"), key("events.calendar_feed_combined", "_loan_due_components")
CASES = {
    _RESUME: liveness(_RESUME, ((_certificate, "due_lte", timedelta(minutes=5)),), _resume, scoped=False),
    _CLEAN: liveness(_CLEAN, (
        (_receipt("not_before", next_attempt_at=lambda t, v: v - DAY), "due_lte", timedelta()),
        (_receipt("next_attempt_at", not_before=lambda t, v: v - DAY), "due_lte", timedelta()),
        (_receipt("lease_until", not_before=lambda t, v: v - DAY, next_attempt_at=lambda t, v: v - DAY), "due_lte", timedelta())),
        _cleanup, scoped=False, per_probe=True, flag=True),
    _PURGE: callable_case(_PURGE, purge),
    _IMPORT: callable_case(_IMPORT, register_imported),
    _TERM: callable_case(_TERM, term_end),
    _LOAN: callable_case(_LOAN, loan_due),
}
DATABASE_CASES = set(CASES)
