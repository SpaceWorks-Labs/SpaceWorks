"""F22: giving up a handle ends something about yourself, so only a space frozen for a move refuses it."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import AccountProfile, Makerspace, MakerspaceMembership, MemberProfile, PublicHandle
from apps.makerspaces.public_profile_handles import claim_handle
from apps.space_controls.models import SpaceControlState
from apps.tenant_migration.models import SourceMigrationGate
from tests.events.checkin_helpers import make_member, make_space

pytestmark = pytest.mark.django_db
RELEASE = "/api/v1/member/profile/handle"


def holder(slug):
    space = make_space(slug)
    user = make_member(space)
    membership = MakerspaceMembership.objects.get(makerspace=space, user=user)
    profile, _ = MemberProfile.objects.get_or_create(membership=membership)
    account_profile_for(user)
    claim_handle(user, f"h-{slug}")
    PublicHandle.objects.filter(user=user).update(profile=profile)
    AccountProfile.objects.filter(user=user).update(public_visible=True, public_consented_at=timezone.now())
    return space, user


def release(user):
    client = APIClient()
    client.force_authenticate(user)
    return client.delete(RELEASE)


def paused(space):
    SpaceControlState.objects.update_or_create(makerspace=space, defaults={
        "suspended_at": timezone.now(), "suspension_reason": "test"})
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)


def read_only(space):
    SpaceControlState.objects.update_or_create(makerspace=space, defaults={
        "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL})


def archived(space):
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())


@pytest.mark.parametrize("close", [paused, read_only, archived])
def test_a_closed_space_does_not_hold_a_person_to_their_public_profile(close):
    space, user = holder(f"rel-{close.__name__.replace('_', '-')}")
    close(space)
    assert release(user).status_code == 204
    assert not PublicHandle.objects.filter(user=user).exists()
    assert not AccountProfile.objects.get(user=user).public_visible


def test_a_space_frozen_for_a_move_refuses_the_release():
    space, user = holder("rel-frozen")
    now = timezone.now()
    SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
        "state": "quiesced", "owner_id": uuid4(), "heartbeat_at": now, "lease_expires_at": now + timedelta(hours=1)})
    assert release(user).status_code == 423
    assert PublicHandle.objects.filter(user=user).exists()
    assert AccountProfile.objects.get(user=user).public_visible
