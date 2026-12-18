"""Actor and tenant boundaries for personal reads and superadmin identity."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib.auth.models import AnonymousUser

from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.rbac_bookings import scope_personal_bookings
from apps.accounts.rbac_notifications import (
    personal_notification_membership_refused,
    scope_notification_policy,
    scope_personal_notifications,
)
from apps.accounts.rbac_superadmin import _id_in, _is_superadmin
from apps.bookings.models import Booking
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import request_scope
from apps.notifications.models_inbox import MemberNotificationPreference

from .deletion_factories import booking
from .ua1_helpers import community, person, space

pytestmark = pytest.mark.django_db


@pytest.fixture
def personal_rows():
    home, other = space("mut-final-personal-home"), space("mut-final-personal-other")
    actor, peer = person("mut-final-personal-owner"), person("mut-final-personal-peer")
    local_booking = booking(actor, home)
    other_booking = booking(actor, other)
    booking(peer, home)
    local_preference = MemberNotificationPreference.objects.create(
        makerspace=home, user=actor, feature="events", channel="email",
    )
    other_preference = MemberNotificationPreference.objects.create(
        makerspace=other, user=actor, feature="events", channel="email",
    )
    peer_preference = MemberNotificationPreference.objects.create(
        makerspace=home, user=peer, feature="events", channel="email",
    )
    return SimpleNamespace(
        home=home, other=other, actor=actor,
        local_booking=local_booking, other_booking=other_booking,
        local_preference=local_preference, other_preference=other_preference, peer_preference=peer_preference,
    )


@pytest.mark.parametrize("makerspace_id", [0, -1, True, "5"])
def test_personal_bookings_reject_invalid_makerspace_ids(makerspace_id):
    actor = person("mut-final-bookings-invalid-id")
    with pytest.raises(ValueError) as error:
        scope_personal_bookings(actor, Booking.objects.none(), makerspace_id=makerspace_id)
    assert str(error.value) == "Own bookings require a persisted makerspace id."


@pytest.mark.parametrize("makerspace_id", [1, 2])
def test_personal_bookings_accept_first_positive_ids(makerspace_id):
    actor = person("mut-final-bookings-valid-id")
    rows = scope_personal_bookings(actor, Booking.objects.none(), makerspace_id=makerspace_id)
    assert list(rows.values_list("pk", flat=True)) == []


@pytest.mark.parametrize("makerspace_id", [0, -1, True, "5"])
def test_notification_policy_rejects_invalid_makerspace_ids(makerspace_id):
    with pytest.raises(ValueError) as error:
        scope_notification_policy(MemberNotificationPreference.objects.all(), makerspace_id=makerspace_id)
    assert str(error.value) == "Notification policy requires a persisted makerspace id."


@pytest.mark.parametrize("makerspace_id", [1, 2])
def test_notification_policy_accepts_first_positive_ids(makerspace_id):
    rows = scope_notification_policy(MemberNotificationPreference.objects.none(), makerspace_id=makerspace_id)
    assert list(rows.values_list("pk", flat=True)) == []


@pytest.mark.parametrize("actor_case", [
    pytest.param(None, id="missing-actor"),
    pytest.param(AnonymousUser(), id="anonymous"),
    pytest.param({"is_active": False}, id="inactive"),
    pytest.param({"access_status": User.AccessStatus.RESTRICTED}, id="restricted"),
    pytest.param({"is_tenant_dump_stub": True}, id="tenant-dump-stub"),
])
def test_personal_queries_refuse_invalid_actors(personal_rows, actor_case, monkeypatch):
    actor = actor_case
    if isinstance(actor_case, dict):
        actor = personal_rows.actor
        for field, value in actor_case.items():
            monkeypatch.setattr(actor, field, value)

    bookings = scope_personal_bookings(actor, Booking.objects.all(), makerspace_id=personal_rows.home.pk)
    notifications = scope_personal_notifications(actor, MemberNotificationPreference.objects.all())
    assert list(bookings.values_list("pk", flat=True)) == []
    assert list(notifications.values_list("pk", flat=True)) == []


def test_personal_queries_keep_owned_rows_for_active_and_account_only_tenants(personal_rows):
    rows = personal_rows
    community(rows.actor, rows.home)
    assert personal_notification_membership_refused(rows.actor, rows.home.pk) is False
    assert personal_notification_membership_refused(rows.actor, rows.other.pk) is False

    for tenant, expected in [(rows.home, rows.local_booking), (rows.other, rows.other_booking)]:
        bookings = scope_personal_bookings(rows.actor, Booking.objects.all(), makerspace_id=tenant.pk)
        assert list(bookings.values_list("pk", flat=True)) == [expected.pk]
    notifications = scope_personal_notifications(rows.actor, MemberNotificationPreference.objects.order_by("pk"))
    assert list(notifications.values_list("pk", flat=True)) == [rows.local_preference.pk, rows.other_preference.pk]

    policy = scope_notification_policy(MemberNotificationPreference.objects.order_by("pk"), makerspace_id=rows.home.pk)
    assert list(policy.values_list("pk", flat=True)) == [rows.local_preference.pk, rows.peer_preference.pk]


def test_personal_queries_refuse_owned_rows_in_revoked_membership_tenant(personal_rows):
    rows = personal_rows
    community(rows.actor, rows.home)
    community(rows.actor, rows.other, status="revoked")
    assert personal_notification_membership_refused(rows.actor, rows.other.pk) is True

    bookings = scope_personal_bookings(rows.actor, Booking.objects.all(), makerspace_id=rows.other.pk)
    assert list(bookings.values_list("pk", flat=True)) == []
    notifications = scope_personal_notifications(rows.actor, MemberNotificationPreference.objects.order_by("pk"))
    assert list(notifications.values_list("pk", flat=True)) == [rows.local_preference.pk]


@pytest.mark.parametrize(("is_superuser", "role"), [
    (True, User.Role.REQUESTER),
    (False, User.Role.SUPERADMIN),
], ids=["flag-only", "role-only"])
def test_personal_queries_apply_superadmin_scope_for_either_marker(personal_rows, is_superuser, role):
    rows = personal_rows
    rows.actor.is_superuser, rows.actor.role = is_superuser, role
    Makerspace.objects.filter(pk=rows.other.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    booking_queryset = Booking.objects.all()
    notification_queryset = MemberNotificationPreference.objects.all()

    with request_scope(), patch.object(rbac, "scope_by_makerspace", wraps=rbac.scope_by_makerspace) as scope:
        bookings = scope_personal_bookings(rows.actor, booking_queryset, makerspace_id=rows.home.pk)
        scope.assert_called_once_with(rows.actor, booking_queryset, makerspace_field="space__makerspace_id")
        assert list(bookings.values_list("pk", flat=True)) == [rows.local_booking.pk]
        scope.reset_mock()

        notifications = scope_personal_notifications(rows.actor, notification_queryset)
        scope.assert_called_once_with(rows.actor, notification_queryset)
        assert list(notifications.values_list("pk", flat=True)) == [rows.local_preference.pk]


@pytest.mark.parametrize("makerspace_id", [None, "not-an-id"])
def test_id_in_returns_false_for_uncastable_ids(makerspace_id):
    assert _id_in(makerspace_id, {1, 2}) is False


def test_superadmin_identity_refuses_an_ordinary_actor_and_a_platform_stub():
    requester = SimpleNamespace(is_authenticated=True, is_superuser=False, role=User.Role.REQUESTER)
    stub = SimpleNamespace(is_authenticated=True, is_superuser=False, role=User.Role.SUPERADMIN, is_tenant_dump_stub=True)
    assert _is_superadmin(requester) is False
    assert _is_superadmin(stub) is False


def test_superadmin_identity_accepts_a_platform_actor_without_the_stub_attribute():
    actor = SimpleNamespace(is_authenticated=True, is_superuser=False, role=User.Role.SUPERADMIN)
    assert _is_superadmin(actor) is True
