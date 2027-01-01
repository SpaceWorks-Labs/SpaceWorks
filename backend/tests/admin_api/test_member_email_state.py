"""The console is told when a member mail cannot go out, and who may switch it on (decision 2448)."""
import pytest
from django.urls import reverse

from apps.integrations.models import NotificationPreference
from tests.makerspaces.test_membership_admission_matrix import _setup

pytestmark = pytest.mark.django_db


def _row(client, space):
    rows = client.get(reverse("admin-makerspaces")).data
    return next(row for row in rows if row["id"] == space.pk)["member_email"]


def test_off_by_default_then_on_once_the_space_allows_it():
    from rest_framework.test import APIClient
    space, actor, _applicant, _plan, _ = _setup("approval")
    space.enabled_modules = sorted({*space.enabled_modules, "email"})
    space.save(update_fields=["enabled_modules"])
    client = APIClient()
    client.force_authenticate(actor)
    assert _row(client, space) == {"members": "notifications", "events": "notifications", "can_change": True}
    NotificationPreference.objects.create(makerspace=space, feature="members", channel="email", enabled=True)
    assert _row(client, space)["members"] is None
    space.enabled_modules = [key for key in space.enabled_modules if key != "email"]
    space.save(update_fields=["enabled_modules"])
    assert _row(client, space)["members"] == "features"


def test_staff_who_cannot_manage_the_space_are_given_no_link():
    from rest_framework.test import APIClient

    from apps.makerspaces.models import MakerspaceMembership
    from tests.test_issue import make_member

    space, _actor, _applicant, _plan, _ = _setup("approval")
    desk = make_member(f"desk-{space.pk}", space, MakerspaceMembership.Role.INVENTORY_MANAGER)
    client = APIClient()
    client.force_authenticate(desk)
    assert _row(client, space)["can_change"] is False
