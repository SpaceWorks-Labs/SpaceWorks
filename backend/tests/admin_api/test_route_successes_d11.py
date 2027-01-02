"""D11: successes nothing else proved with their effect and audit row."""
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import GuestPassInvite
from tests.admin_api.test_flow_staff_cards_1_0_0 import _staff_world
from tests.makerspaces.test_guest_staff_invites_2292 import World

pytestmark = pytest.mark.django_db


def test_a_withdrawn_guest_invitation_is_marked_and_audited_without_the_address():
    cache.clear()
    world = World()
    world.issue(world.elsewhere.email)
    invite = GuestPassInvite.objects.get()
    assert world.manager.post(world.url("admin-guest-invitation-withdraw", invite.pk)).status_code == 204
    invite.refresh_from_db()
    assert invite.withdrawn_at is not None
    row = AuditLog.objects.get(makerspace=world.space, action="membership.guest_invite_withdrawn")
    assert row.actor_id == world.manager_user.pk and world.elsewhere.email not in str(row.meta)


def test_a_recorded_staff_card_print_counts_once_and_is_audited():
    cache.clear()
    space, client, _foreign, (first, *_rest) = _staff_world()
    space.enabled_features = [*space.enabled_features, "membership.card_desk_print"]
    space.save(update_fields=["enabled_features"])
    issued = client.post(reverse("admin-staff-cards", args=[space.pk]), {"membership_id": first.pk}, format="json")
    assert issued.status_code == 201, issued.data
    url = reverse("admin-staff-card-print-face", args=[issued.data["id"]])
    body = {"operation_id": str(uuid4()), "card_ids": [issued.data["id"]]}
    assert [client.post(url, body, format="json").status_code for _ in range(2)] == [204, 204]
    assert AuditLog.objects.filter(makerspace=space, action="staff_card.printed").count() == 1
