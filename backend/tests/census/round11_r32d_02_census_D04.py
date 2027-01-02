"""Round 32 lane D shard 02 (decisions 627, 760, 1016): private photo cutouts (persisted member-card world of ``tests/parity_0120/bg_eraser``), real function bodies.

* ``cutouts._claim``  a RUNNING row is picked up again only STRICTLY after ``updated_at + 15 min`` (elapsed seconds, inclusive at the instant, one microsecond later it is taken); a queued row is always taken
* ``cutouts._fail``   a final failure stamps ``finished_at`` with the call instant; a retryable one (attempts left) stamps nothing and answers the backoff seconds
* ``cutouts.request`` a holder's own request records ``consent_at`` as the call instant; a staff request records none; an already queued request is returned unchanged
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key

STALE = timedelta(minutes=15)


def _world(patch, slug):
    from tests.parity_0120.bg_eraser.test_cutouts import _setup
    patch.setattr("apps.card_designs.tasks.dispatch_cutout", lambda cutout_id: None)
    return _setup(slug + uuid4().hex[:8])


def _row(space, sm, card, **columns):
    from apps.card_designs.models_cutout import CardPhotoCutout
    return CardPhotoCutout.objects.create(makerspace=space, requested_by=sm, source_key=card.photo_object_key, member_card=card, **columns)


def _set(row, **columns):
    type(row).objects.filter(pk=row.pk).update(**columns)
    row.refresh_from_db()
    return row


def claim(case, patch):
    from apps.card_designs import cutouts
    space, sm, _user, card = _world(patch, "r32d-claim")
    row = _row(space, sm, card, state="running", attempts=1)
    updated = case.bounds[1]
    for at, taken in ((updated + STALE - EDGE, False), (updated + STALE, False), (updated + STALE + EDGE, True)):
        _set(row, state="running", attempts=1, updated_at=updated)
        freeze(patch, at)
        got = cutouts._claim(row.pk)
        assert (got is not None) is taken and (got is None or got.attempts == 2), (case.name, at)
    _set(row, state="queued", attempts=0, updated_at=updated)
    freeze(patch, updated + EDGE)
    assert cutouts._claim(row.pk).attempts == 1, (case.name, "queued rows are always claimed")


def fail(case, patch):
    from apps.card_designs import cutouts
    space, sm, _user, card = _world(patch, "r32d-fail")
    row = _row(space, sm, card, state="running", attempts=1)
    for at in edges(case):
        freeze(patch, at)
        _set(row, state="running", attempts=1, finished_at=None, error_code="")
        assert cutouts._fail(row, "boom", retryable=True) == cutouts.BACKOFF_SECONDS[0], (case.name, at)
        row.refresh_from_db()
        assert row.state == "queued" and row.finished_at is None, (case.name, at)
        _set(row, state="running", attempts=cutouts.MAX_ATTEMPTS, finished_at=None)
        assert cutouts._fail(row, "boom", retryable=True) is None
        row.refresh_from_db()
        assert row.state == "failed" and row.finished_at == at and row.error_code == "boom", (case.name, at)


def request(case, patch):
    from apps.card_designs import cutouts
    from apps.card_designs.models_cutout import CardPhotoCutout
    space, sm, _user, card = _world(patch, "r32d-request")
    for at in edges(case):
        CardPhotoCutout.objects.filter(member_card=card).delete()
        freeze(patch, at)
        holder = cutouts.request(sm, "member_card", card, by_holder=True, consent=True)
        assert holder.consent_at == at and holder.by_holder and holder.state == "queued", (case.name, at)
        freeze(patch, at + timedelta(days=1))
        assert cutouts.request(sm, "member_card", card, by_holder=True, consent=True).pk == holder.pk and holder.consent_at == at
        CardPhotoCutout.objects.filter(pk=holder.pk).delete()
        staff = cutouts.request(sm, "member_card", card)
        assert staff.consent_at is None and not staff.by_holder, (case.name, at)


_C = "card_designs.cutouts"
CASES = {key(_C, "_claim"): claim, key(_C, "_fail"): fail, key(_C, "request"): request}
DATABASE_CASES = set(CASES)
