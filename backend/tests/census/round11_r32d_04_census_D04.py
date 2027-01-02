"""Round 32 lane D shard 04 (decisions 627, 760, 1016): card downloads, card email and card jobs (persisted ``tests/l3_local`` card world), real function bodies.

* ``downloads.record_download``   one audit row per card per 10 elapsed minutes: a second download at ``first + 10 min`` is still deduplicated (``created_at >= now - WINDOW``), one microsecond later it is audited
* ``email.card_email_outcome``    an explicit resend is refused during the cooldown and stamps ``last_emailed_at`` at the instant the outbox accepts it
* ``jobs.enqueue``                an identical finished job is returned as-is only while ``result_expires_at > now`` (strict); at the expiry instant a NEW job is queued
"""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def _card(slug):
    from apps.makerspaces import member_card_services as cards
    from tests.l3_local.helpers import card_space, manager, member
    space = card_space(slug + "-" + uuid4().hex[:8])
    sm = manager(space)
    return space, sm, cards.issue_card(sm, member(space)[1])


def download(case, patch):
    from apps.card_designs import downloads
    first = case.bounds[1]
    freeze(patch, first - timedelta(days=1))
    _space, sm, card = _card("r32d-dl")
    window = downloads.WINDOW
    from apps.audit import services as audit_services
    from apps.audit.models import AuditLog
    from tests.census.round11_mk_world_census_D04 import freeze_module
    rows = AuditLog.objects.filter(action="member_card.downloaded", target_id=str(card.pk))
    for at, audited in ((first, True), (first + window - EDGE, False), (first + window, False), (first + window + EDGE, True)):
        freeze(patch, at)
        freeze_module(patch, audit_services, at)  # the audit recorder stamps with datetime.now(UTC), not timezone.now
        before = rows.count()
        downloads.record_download(sm, "member_card", card, "pdf", "front")
        assert (rows.count() - before == 1) is audited and rows.count() - before in (0, 1), (case.name, at, rows.count(), before)
        if audited:
            assert rows.order_by("-created_at", "-pk").first().created_at == at, (case.name, at)


def card_email(case, patch):
    from apps.card_designs import email
    _space, _sm, card = _card("r32d-mail")
    queued = []
    patch.setattr(email, "_write_card_email", lambda kind, row: queued.append(kind) or SimpleNamespace(status="pending"))
    cooldown = email.EXPLICIT_COOLDOWN
    last = case.bounds[1]
    for at, sent in ((last + cooldown - EDGE, False), (last + cooldown, True), (last + cooldown + EDGE, True)):
        type(card).objects.filter(pk=card.pk).update(last_emailed_at=last)
        card.refresh_from_db()
        freeze(patch, at)
        del queued[:]
        assert email.card_email_outcome("member_card", card, explicit=True) == ("queued" if sent else "refused")
        assert queued == (["member_card"] if sent else []), (case.name, at)
        card.refresh_from_db()
        assert card.last_emailed_at == (at if sent else last), (case.name, at)


def enqueue(case, patch):
    from apps.card_designs import jobs
    from apps.card_designs.models import CardJob
    expires = case.bounds[1]
    for at, same in ((expires - EDGE, True), (expires, False), (expires + EDGE, False)):
        space, sm, card = _card("r32d-job")
        first, created = jobs.enqueue(sm, space, "zip", scope="member_cards", targets=[card.pk])
        assert created
        CardJob.objects.filter(pk=first.pk).update(state="succeeded", result_expires_at=expires)
        freeze(patch, at)
        again, created_again = jobs.enqueue(sm, space, "zip", scope="member_cards", targets=[card.pk])
        assert (again.pk == first.pk and not created_again) is same and created_again is (not same), (case.name, at)


_C = "card_designs."
CASES = {key(_C + "downloads", "record_download"): download, key(_C + "email", "card_email_outcome"): card_email, key(_C + "jobs", "enqueue"): enqueue}
DATABASE_CASES = set(CASES)
