"""Round 2 of line-spaces-02: legacy loan periods and the profile-open sweep."""
from types import SimpleNamespace

import pytest

from apps.makerspaces import notifications_profile_open
from apps.makerspaces.loan_policy import loan_days
from apps.makerspaces.models import AccountProfile
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from apps.makerspaces.module_install import install_module
from tests.makerspaces.l4_helpers import member
from tests.return_helpers import make_space, make_user


def test_legacy_out_of_range_default_loan_days_is_clamped():
    policy = MakerspaceLoanPolicy(default_loan_days=4_000_000)

    assert loan_days(None, policy=policy) == 365


def test_legacy_out_of_range_product_loan_days_is_clamped():
    policy = MakerspaceLoanPolicy(default_loan_days=4_000_000)
    product = SimpleNamespace(loan_days=4_000_000, category_id=None)

    assert loan_days(None, [product], policy=policy) == 365


def test_in_range_loan_days_are_unchanged():
    policy = MakerspaceLoanPolicy(default_loan_days=14)
    product = SimpleNamespace(loan_days=3, category_id=None)

    assert loan_days(None, policy=policy) == 14
    assert loan_days(None, [product], policy=policy) == 3


@pytest.mark.django_db
def test_profile_open_sweep_reaches_past_a_full_page_of_stuck_rows(settings, monkeypatch):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    monkeypatch.setattr(notifications_profile_open, "BATCH", 5)
    for index in range(5):  # one full page of profiles with no home space: they never progress
        stuck = make_user(f"profile-stuck-{index}", account_kind="member")
        AccountProfile.objects.update_or_create(
            user=stuck, defaults={"is_visible": True, "open_notice_pending": True},
        )
    space = make_space("profile-open-pages")
    install_module(space, "membership")
    membership = member("profile-open-pages", space)
    profile, _ = AccountProfile.objects.update_or_create(
        user=membership.user, defaults={"is_visible": True, "open_notice_pending": True},
    )

    assert notifications_profile_open.send_open_notices() == 1
    profile.refresh_from_db()
    assert profile.open_notice_pending is False
    assert AccountProfile.objects.filter(open_notice_pending=True).count() == 5
