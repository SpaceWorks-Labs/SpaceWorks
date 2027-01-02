"""Round 2 of line-spaces-02: legacy loan periods and the profile-open sweep."""
from types import SimpleNamespace

import pytest
from django.db.models import QuerySet

from apps.makerspaces import account_profile, notifications_profile_open, profile_images
from apps.makerspaces.loan_policy import loan_days
from apps.makerspaces.models import AccountProfile
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from apps.makerspaces.module_install import install_module
from apps.operations import sweep_isolation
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


def _three_people(slug):
    space = make_space(slug)
    install_module(space, "membership")
    people = [member(f"{slug}-{name}", space).user for name in ("first", "middle", "last")]
    return space, people


def _notices(space):
    from apps.integrations.models_contract import NotificationEnvelope

    return sorted(NotificationEnvelope.objects.filter(
        makerspace=space, source_kind=notifications_profile_open.KIND).values_list("recipient_id", flat=True))


@pytest.mark.django_db
def test_one_account_whose_notice_fails_does_not_hold_up_the_others(settings, monkeypatch):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, (first, middle, last) = _three_people("profile-open-broken")
    AccountProfile.objects.filter(user__in=[first, middle, last]).delete()
    for user in (first, middle, last):
        AccountProfile.objects.create(user=user, is_visible=True, open_notice_pending=True)
    real = profile_images.home_space

    def home(user):
        if user.pk == middle.pk:
            raise RuntimeError("broken account")
        return real(user)

    monkeypatch.setattr(profile_images, "home_space", home)
    with sweep_isolation.collect() as failures:
        assert notifications_profile_open.send_open_notices() == 2
    assert failures.summary == "failed=1 job=profile_open_notice first_error=RuntimeError"
    assert _notices(space) == [first.pk, last.pk]
    assert list(AccountProfile.objects.filter(open_notice_pending=True).values_list("user_id", flat=True)) == [middle.pk]

    assert notifications_profile_open.send_open_notices() == 0  # nobody is told twice
    assert _notices(space) == [first.pk, last.pk]

    monkeypatch.setattr(profile_images, "home_space", real)
    assert notifications_profile_open.send_open_notices() == 1
    assert _notices(space) == [first.pk, middle.pk, last.pk]


@pytest.mark.django_db
def test_a_notice_whose_sent_mark_fails_is_taken_back(settings, monkeypatch):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, (first, middle, last) = _three_people("profile-open-half")
    for user in (first, middle, last):
        AccountProfile.objects.update_or_create(user=user, defaults={"is_visible": True, "open_notice_pending": True})
    real = QuerySet.update

    def update(rows, **values):
        if "open_notice_pending" in values and rows.filter(user=middle).exists():
            raise RuntimeError("the mark was not kept")
        return real(rows, **values)

    monkeypatch.setattr(QuerySet, "update", update)
    assert notifications_profile_open.send_open_notices() == 2
    assert _notices(space) == [first.pk, last.pk]


@pytest.mark.django_db
def test_an_account_whose_profile_cannot_be_opened_does_not_hold_up_the_others(settings, monkeypatch):
    """Also with room for one account in a run: the broken one is not at the front of every run."""
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    monkeypatch.setattr(notifications_profile_open, "BATCH", 1)
    _space, people = _three_people("profile-open-missing")
    AccountProfile.objects.all().delete()
    broken = people[0]
    real = account_profile.account_profile_for

    def open_profile(user):
        if user.pk == broken.pk:
            raise RuntimeError("broken account")
        return real(user)

    monkeypatch.setattr(account_profile, "account_profile_for", open_profile)
    for _run in range(3):
        notifications_profile_open.send_open_notices()
    assert set(AccountProfile.objects.values_list("user_id", flat=True)) == {people[1].pk, people[2].pk}
