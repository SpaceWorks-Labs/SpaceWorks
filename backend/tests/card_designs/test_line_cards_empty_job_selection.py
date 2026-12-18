from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.card_designs import jobs
from apps.card_designs.views_jobs import member_card_targets
from apps.makerspaces.models import MembershipPlan, MembershipTerm
from tests.card_designs.flow_cd_world import build, send
from tests.l3_local.helpers import issue, member


@pytest.mark.django_db
def test_explicitly_empty_member_card_selection_does_not_queue_every_card():
    world = build("cards-empty-job")
    _, membership = member(world.space, "holder")
    issue(world.space, membership, world.sm)
    response = send(world.sm, "admin-member-card-jobs", {"makerspace_id": world.space.pk},
                    {"kind": "zip", "card_ids": []})
    assert (response.status_code, response.data["targets"].code) == (400, "invalid")
    assert not world.space.card_jobs.exists()


@pytest.mark.django_db
def test_plan_and_expiry_require_the_same_membership_term():
    world = build("card-job-same-term")
    _, membership = member(world.space, "two-terms")
    card = issue(world.space, membership, world.sm)
    other_plan = MembershipPlan.objects.create(makerspace=world.space, name="Different")
    now = timezone.now()
    MembershipTerm.objects.create(membership=membership, plan=world.plan, starts_at=now - timedelta(days=1),
                                  ends_at=now + timedelta(days=25))
    MembershipTerm.objects.create(membership=membership, plan=other_plan, starts_at=now - timedelta(days=1),
                                  ends_at=now + timedelta(days=2))
    assert member_card_targets(world.space, {"plan_id": world.plan.pk, "expiring_within_days": 5}) == []
    assert member_card_targets(world.space, {"plan_id": other_plan.pk, "expiring_within_days": 5}) == [card.pk]


def test_bulk_target_limit_reads_at_most_one_more_id_than_the_cap(monkeypatch):
    ids = Mock(count=Mock(return_value=10000))
    cap = jobs.CAPS["zip"]
    slices = []

    def slice_ids(query, limit):
        slices.append(limit)
        return range(cap + 1)

    type(ids).__getitem__ = slice_ids
    monkeypatch.setattr(jobs, "require_pii_access", Mock())
    with pytest.raises(ValidationError) as caught:
        jobs.select_targets(object(), SimpleNamespace(pk=1), "zip", ids)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"targets": "invalid"})
    assert slices == [slice(None, cap + 1)]
    ids.count.assert_called_once_with()
