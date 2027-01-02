"""Round 32 lane D shard 05 (decisions 627, 760, 1016): card design saves and photo batches (persisted ``tests/l3_local`` card world), real function bodies.

* ``designs.save``             the ``card_design.saved`` audit is written only when the actor has NO earlier revision in the last 10 elapsed minutes: a save at ``first + 10 min`` is still silent
                               (``created_at >= now - window``), one microsecond later it audits again; each save stamps its revision with the call instant
* ``photo_batch.create``       ``expires_at`` is the call instant plus 7 ELAPSED days (never 7 calendar days across a DST change)
* ``views_jobs.member_card_targets`` ``expiring_within_days=N`` keeps a card whose active term ends ``<= now + N days`` (elapsed days, inclusive) and drops one microsecond beyond
* ``photo_batch.add_files``    a batch accepts uploads while ``expires_at > now``; at the expiry instant it is refused as no longer open
"""
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key


def _space(slug):
    from tests.l3_local.helpers import card_space, manager
    space = card_space(slug + "-" + uuid4().hex[:8])
    return space, manager(space)


def _design(space, sm):
    from apps.card_designs.models import CardDesign
    from tests.l3_local.helpers import client
    from apps.makerspaces.models import MembershipPlan
    plan = MembershipPlan.objects.create(makerspace=space, name="Monthly")
    made = client(sm).post(f"/api/v1/admin/makerspaces/{space.pk}/card-designs", {"plan_id": plan.pk}, format="json")
    assert made.status_code == 201, made.content
    return CardDesign.objects.get(pk=made.json()["id"])


def save(case, patch):
    from apps.audit.models import AuditLog
    from apps.card_designs import designs
    from apps.card_designs.default_templates import build
    from apps.card_designs.models import CardDesignRevision
    window = designs.SAVE_AUDIT_WINDOW
    first = case.bounds[1]
    for gap, audited in ((window - EDGE, False), (window, False), (window + EDGE, True)):
        freeze(patch, first - timedelta(days=1))
        space, sm = _space("r32d-save")
        design = _design(space, sm)
        for step, (style, at) in enumerate((("bold", first), ("minimal", first + gap))):
            freeze(patch, at)
            design.refresh_from_db()
            saved = designs.save(sm, design, build(style, "member_cards"), expected_revision=design.revision)
            assert CardDesignRevision.objects.get(design=saved, revision=saved.revision).created_at == at, (case.name, gap, step)
            rows = AuditLog.objects.filter(action="card_design.saved", target_id=str(design.pk)).count()
            assert rows == (1 if step == 0 else 1 + int(audited)), (case.name, gap, step, rows)


def batch_create(case, patch):
    from apps.card_designs import photo_batch
    for at in edges(case):
        space, sm = _space("r32d-batch")
        freeze(patch, at)
        batch = photo_batch.create(sm, space, "member_card", None, holders_consented=True, remove_backgrounds=False)
        assert batch.expires_at == at + timedelta(days=7) and batch.state == "draft", (case.name, at)


def add_files(case, patch):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from rest_framework.exceptions import ValidationError
    from apps.card_designs import photo_batch
    space, sm = _space("r32d-addfiles")
    expires = case.bounds[1]
    freeze(patch, expires - timedelta(days=1))
    batch = photo_batch.create(sm, space, "member_card", None, holders_consented=True, remove_backgrounds=False)
    type(batch).objects.filter(pk=batch.pk).update(expires_at=expires)
    batch.refresh_from_db()
    upload = lambda: [SimpleUploadedFile("notes.txt", b"not a photo", content_type="text/plain")]
    freeze(patch, expires - EDGE)
    assert photo_batch.add_files(batch, space, None, upload()) == 1, case.name
    for at in (expires, expires + EDGE):
        freeze(patch, at)
        with pytest.raises(ValidationError) as caught:
            photo_batch.add_files(batch, space, None, upload())
        assert "no longer open" in str(caught.value.detail), (case.name, at)


def card_targets(case, patch):
    from apps.card_designs.views_jobs import member_card_targets
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    from tests.l3_local.helpers import member
    from apps.makerspaces import member_card_services as cards
    space, sm = _space("r32d-targets")
    membership = member(space)[1]
    card = cards.issue_card(sm, membership)
    ends = case.bounds[1]
    plan = MembershipPlan.objects.create(makerspace=space, name="Monthly", interval="monthly", amount=0)
    MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=ends - timedelta(days=40), ends_at=ends, status="active")
    for at, kept in ((ends - timedelta(days=5) - EDGE, False), (ends - timedelta(days=5), True), (ends - timedelta(days=5) + EDGE, True)):
        freeze(patch, at)
        assert (card.pk in member_card_targets(space, {"expiring_within_days": 5})) is kept, (case.name, at)
    freeze(patch, ends)
    assert card.pk in member_card_targets(space, {}) and member_card_targets(space, {"card_ids": [card.pk + 10**6]}) == [], case.name


_C = "card_designs."
CASES = {key(_C + "designs", "save"): save, key(_C + "photo_batch", "create"): batch_create, key(_C + "photo_batch", "add_files"): add_files, key(_C + "views_jobs", "member_card_targets"): card_targets}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/card_designs/views_jobs.py::member_card_targets",  # views_jobs.member_card_query
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
