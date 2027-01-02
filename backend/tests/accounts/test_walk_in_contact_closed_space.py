"""The walk-in reminder link switches mail on, so a paused, read-only or archived space does not take it."""
import pytest
from django.core import signing
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import walk_in_contact as contact
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.space_controls.models import SpaceControlState
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def _link(state):
    cache.clear()
    space = make_space(f"walk-closed-{state}")
    person = User.objects.create_user(username=f"walk-closed-{state}", email="walk-closed@example.test", is_walk_in=True)
    token = signing.dumps({"u": person.pk, "s": space.pk, "a": contact.address_digest(person.email)}, salt=contact.SALT)
    return space, lambda: APIClient().post(reverse("auth-walk-in-contact-confirm"), {"token": token}, format="json")


@pytest.mark.parametrize("state", ["open", "paused", "read-only", "archived"])
def test_only_an_open_space_records_the_confirmation(state):
    space, confirm = _link(state)
    if state == "paused":
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state="suspended")
    elif state == "read-only":
        SpaceControlState.objects.create(makerspace=space, read_only_at=timezone.now(),
                                         read_only_source=SpaceControlState.ReadOnlySource.MANUAL)
    elif state == "archived":
        Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    answer = confirm()
    confirmed = AuditLog.objects.filter(action=contact.CONFIRMED, makerspace=space)
    assert (answer.status_code == 200) is (state == "open"), (answer.status_code, getattr(answer, "data", None))
    assert confirmed.count() == (state == "open")
    assert "walk-closed@" not in str(list(confirmed.values_list("meta", flat=True)))
