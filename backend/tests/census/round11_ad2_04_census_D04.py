"""Round 11, lane ``ad2``, shard 4: card_designs - card jobs (lease, finish, cancel, link, resume, purge) and numbering.

``card_job`` is the one persisted-job builder: every row is a real ``CardJob`` of kind ``email`` (it never takes the
one-bulk-job-per-space slot) in the New York scenario space. A lease, a result expiry and a retention are stored
instants or ELAPSED durations (5 minutes, 7 days), so the boundary is one microsecond and DST never moves it; the
card-number year and the public-check day are the SPACE's local calendar (decision 627), so they roll over at local
midnight, not at the UTC midnight. Expected values are literals. All entries are ``DATABASE_CASES``.
"""
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_ad2_world_census_D04 import (
    DAY, EDGE, edges, fill, freeze, mk_world, register, seed_world,
)
from tests.census.scenarios_census_D04 import key


def card_job(world, **columns):
    from apps.card_designs.models import CardJob
    from apps.makerspaces.models import Makerspace

    columns.setdefault("kind", "email")
    columns.setdefault("idempotency_key", uuid4().hex)
    return fill(CardJob, {Makerspace: world.space}, **columns)


def job_claim(case, patch):
    from apps.card_designs.job_runner import LEASE
    from apps.card_designs.models import CardJob

    world, end = seed_world(case.now), case.bounds[1]
    for at, taken in zip(edges(case), (False, True, True), strict=True):  # a lease is live strictly before its end
        row = card_job(world, lease_until=end)
        freeze(patch, at)
        yield (row.pk,), {}, (row.pk if taken else None), lambda job: job and job.pk
        stored = CardJob.objects.get(pk=row.pk)
        if taken:
            assert (stored.state, stored.started_at, stored.lease_until) == ("running", at, at + LEASE), at
        else:
            assert (stored.state, stored.started_at, stored.lease_until) == ("queued", None, end), at
    done = card_job(world, state="succeeded")
    yield (done.pk,), {}, None, None  # a finished job is never leased again


def job_audits(row):
    from apps.audit.models import AuditLog

    return AuditLog.objects.filter(makerspace_id=row.makerspace_id,
                                   target_type="card_designs.cardjob", target_id=str(row.pk))


def job_finish(invoke, case, patch):
    from apps.card_designs.models import CardJob

    world = seed_world(case.now)
    end = case.bounds[1]
    result = ("census/key", 5, "application/pdf")
    for at in edges(case):
        row = card_job(world, state="running", lease_until=end, attempts=1, error_code="prior")
        row.attempts = 2
        freeze(patch, at)
        assert invoke(row, "succeeded", result=result) is True
        stored = CardJob.objects.get(pk=row.pk)
        assert (stored.state, stored.finished_at, stored.lease_until, stored.error_code, stored.attempts) == (
            "succeeded", at, None, "", 2,
        ), at
        assert (stored.result_key, stored.result_size, stored.result_content_type) == result
        assert stored.result_expires_at == at + 7 * DAY, at
        assert list(job_audits(row).values_list("action", "meta")) == [
            ("card_job.succeeded", {"job_id": row.pk, "kind": row.kind, "done": row.done, "failed": row.failed,
                                   "capped": 0, "revoked_skips": 0}),
        ]

        for change in ({"lease_until": end + DAY}, {"state": "cancelled"}):
            stale = card_job(world, state="running", lease_until=end)
            rows = CardJob.objects.filter(pk=stale.pk)
            rows.update(**change)
            before = rows.values().get()
            assert invoke(stale, "succeeded", result=result) is False
            assert rows.values().get() == before, (at, change)
            assert not job_audits(stale).exists(), (at, change)

    failed = card_job(world, state="running")
    freeze(patch, end)
    assert invoke(failed, "failed", error="census") is True
    failed.refresh_from_db()
    assert (failed.state, failed.finished_at, failed.lease_until, failed.result_expires_at, failed.error_code) == (
        "failed", end, None, None, "census",
    )
    assert list(job_audits(failed).values_list("action", "meta")) == [
        ("card_job.failed", {"job_id": failed.pk, "kind": failed.kind, "done": failed.done, "failed": failed.failed,
                            "capped": 0, "revoked_skips": 0}),
    ]


def job_cancel(case, patch):
    world, end = seed_world(case.now), case.bounds[1]
    row = card_job(world)
    freeze(patch, end - EDGE)
    yield (world.actor, row), {}, ("cancelled", end - EDGE), lambda job: (job.state, job.finished_at)
    freeze(patch, end + DAY)  # a second cancel keeps the first instant
    yield (world.actor, row), {}, ("cancelled", end - EDGE), lambda job: (job.state, job.finished_at)


def job_link(invoke, case, patch):
    from unittest.mock import Mock

    from rest_framework.exceptions import NotFound, ValidationError

    from apps.card_designs import storage
    from tests.census.round11_cs_01_census_D04 import member_card
    from tests.fixed_roles.helpers import staff_account

    world, end = seed_world(case.now), case.bounds[1]
    peer = staff_account(world.space, f"{world.space.slug}-peer")
    card = member_card(world, "Requester target", 1)
    sign = Mock(side_effect=lambda key, *, filename: f"signed:{key}:{filename}")
    patch.setattr(storage, "signed_url", sign)
    row = card_job(world, kind="bulk_sheet", scope="member_cards", targets=[card.pk], state="succeeded",
                   result_key="census/key", result_content_type="application/pdf", requested_by=world.actor,
                   result_expires_at=end)
    open_row = card_job(world, kind="bulk_sheet", scope="member_cards", targets=[card.pk], state="succeeded",
                        result_key="census/open", requested_by=world.actor)
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        sign.reset_mock()
        if live:
            assert invoke(world.actor, row) == f"signed:census/key:cards-{row.pk}.pdf"
            sign.assert_called_once_with("census/key", filename=f"cards-{row.pk}.pdf")
        else:
            with pytest.raises(ValidationError) as refusal:
                invoke(world.actor, row)
            assert refusal.value.status_code == 400
            assert refusal.value.get_codes() == {"detail": "invalid"}
            assert refusal.value.detail == {"detail": "This file has expired. Run the job again."}
            sign.assert_not_called()
        assert list(job_audits(row).values_list("action", "actor_id", "meta")) == [
            ("card_job.result_downloaded", world.actor.pk, {"job_id": row.pk}),
        ], at
    assert invoke(world.actor, open_row.pk) == f"signed:census/open:cards-{open_row.pk}.bin"
    freeze(patch, end - EDGE)
    sign.reset_mock()
    with pytest.raises(NotFound) as refusal:
        invoke(peer, row.pk)
    assert (refusal.value.status_code, refusal.value.get_codes()) == (404, "not_found")
    sign.assert_not_called()
    assert job_audits(row).count() == 1


def job_resume(case, patch):
    from apps.card_designs import tasks

    world, end = seed_world(case.now), case.bounds[1]
    unleased = card_job(world, state="queued")
    lapsing = card_job(world, state="running", lease_until=end)
    card_job(world, state="running", lease_until=end + DAY)
    card_job(world, state="succeeded")
    sent = []
    patch.setattr(tasks, "dispatch", sent.append)
    for at, want in zip(edges(case), ([unleased.pk], [unleased.pk, lapsing.pk], [unleased.pk, lapsing.pk]),
                        strict=True):  # a running job is rediscovered once its lease is at or past its end
        freeze(patch, at)
        sent.clear()
        yield (), {}, want, lambda _: sorted(sent)


def job_purge(case, patch):
    from apps.card_designs import storage
    from apps.card_designs.models import CardJob

    world, end = seed_world(case.now), case.bounds[1]
    deleted = []
    patch.setattr(storage, "delete", deleted.append)
    for at, gone in zip(edges(case), (False, True, True), strict=True):
        row = card_job(world, state="succeeded", result_key="census/" + uuid4().hex[:8], result_size=9,
                       result_expires_at=end)
        deleted.clear()
        freeze(patch, at)
        yield (), {}, ([row.result_key] if gone else []), lambda _: list(deleted)
        stored = CardJob.objects.get(pk=row.pk)
        assert (stored.result_key, stored.result_size) == (("", 0) if gone else (row.result_key, 9)), at
        CardJob.objects.all().delete()
    keyless = card_job(world, state="succeeded", result_expires_at=end - DAY)
    deleted.clear()
    yield (), {}, [], lambda _: list(deleted)  # an expired row with no object has nothing to remove
    assert CardJob.objects.filter(pk=keyless.pk).exists()


def numbered(case):
    seen, out = {}, []
    for day in (case.date, case.date + DAY, case.date + DAY):  # year rolls over at the space's local midnight
        seen[day.year] = seen.get(day.year, 0) + 1
        out.append(f"CEN-{day.year}-{seen[day.year]:03d}")
    return out


def staff_number(case, patch):
    from apps.card_designs import staff_card_numbering
    from apps.makerspaces.models import MakerspaceMembership

    mk = mk_world(case)
    staff_card_numbering.save(mk.space, "CEN", "{PREFIX}-{YYYY}-{SEQ:3}")
    membership = MakerspaceMembership.objects.get(pk=mk.term.membership_id)
    for at, want in zip(edges(case), numbered(case), strict=True):
        freeze(patch, at)
        yield (membership,), {}, want, None


def member_number(case, patch):
    from apps.card_designs.models_numbering import CardNumberScheme
    from apps.makerspaces.models import MakerspaceMembership

    mk = mk_world(case)
    scheme = CardNumberScheme.objects.create(makerspace=mk.space, prefix="CEN", pattern="{PREFIX}-{YYYY}-{SEQ:3}")
    membership = MakerspaceMembership.objects.get(pk=mk.term.membership_id)
    for at, want in zip(edges(case), numbered(case), strict=True):
        freeze(patch, at)
        yield (membership, scheme), {}, want, None


TABLE = (
    ("card_designs.job_runner", "_claim", job_claim),
    ("card_designs.jobs", "cancel", job_cancel),
    ("card_designs.tasks", "resume_card_jobs", job_resume),
    ("card_designs.tasks", "purge_expired_card_job_results", job_purge),
    ("card_designs.staff_card_numbering", "next_number", staff_number),
    ("card_designs.numbering", "next_number", member_number),
)
_FINISH = key("card_designs.job_runner", "_finish")
_LINK = key("card_designs.jobs", "result_link")
CASES = register(TABLE) | {_FINISH: callable_case(_FINISH, job_finish), _LINK: callable_case(_LINK, job_link)}
DATABASE_CASES = set(CASES)
