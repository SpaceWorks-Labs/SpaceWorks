from datetime import timedelta

import pytest
from django.utils import timezone

from apps.makerspaces import guest_pass_day, guest_pass_policy
from apps.makerspaces.guest_pass_queries import visit_summary
from apps.makerspaces.models import GuestPass, GuestPassPolicy
from apps.makerspaces.settings_authority import SettingWriteRefused
from tests.makerspaces.test_guest_passes import _product, _space, manager, user

pytestmark = pytest.mark.django_db


def test_stale_day_pass_product_cannot_be_edited_after_archival():
    space = _space("day-pass-edit-race")
    staff = manager(space)
    product = _product(space, "0")
    guest_pass_day.archive_product(staff, product)

    with pytest.raises(guest_pass_policy.GuestPassError) as refusal:
        guest_pass_day.save_product(staff, space, {"name": "New name"}, product)

    assert (refusal.value.status_code, refusal.value.detail["code"]) == (400, "product_archived")
    product.refresh_from_db()
    assert product.archived_at is not None and not product.is_active


def test_guest_pass_policy_checks_service_authority_and_keeps_default_reads_lazy():
    space = _space("guest-pass-policy-authority", presence_required=True)
    policy = guest_pass_policy.policy_for(space)
    assert guest_pass_policy.update_policy(manager(space), space, {"hard_visit_cap": policy.hard_visit_cap}).pk is None
    with pytest.raises(SettingWriteRefused) as refusal:
        guest_pass_policy.update_policy(user("guest-policy-non-staff"), space, {"hard_visit_cap": 10})
    assert (refusal.value.status_code, refusal.value.detail["code"]) == (403, "setting_not_delegated")
    assert not GuestPassPolicy.objects.filter(makerspace=space).exists()


def test_guest_passes_in_future_do_not_count_as_past_visits():
    space = _space("guest-pass-future-visit")
    visitor = user("future-visitor")
    now = timezone.now()
    starts = now + timedelta(days=1)
    GuestPass.objects.create(
        makerspace=space, holder=visitor, kind=GuestPass.Kind.DAY, valid_from=starts,
        valid_until=starts + timedelta(hours=1), pass_date=starts.date(),
    )

    assert visit_summary(visitor, space, now=now)["visits_30d"] == 0
    assert visit_summary(visitor, space, now=starts)["visits_30d"] == 1
