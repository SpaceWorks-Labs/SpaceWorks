"""R27 / R206: a speaker's check-in access is real, door-only, and ends with its source."""

from datetime import timedelta
from urllib.parse import unquote

import pytest
from django.utils import timezone

from apps.events import event_authority
from apps.events.event_permissions import CHECK_IN, EDIT_DETAILS
from apps.events.models import Event, EventGrantEntitlement, EventStaffGrant
from apps.events.services_staff_grants import revoke_grant, update_permissions
from apps.events.speaker_identity import assign_speaker, claim_speaker, invite_speaker, remove_speaker
from tests.p2_events.helpers import account, event, make_member, make_staff, space

pytestmark = pytest.mark.django_db


def _setup(slug):
    home = space(slug)
    return event(home), make_staff(home), make_member(home, f"{slug}-m")


def _grant(row, user):
    return EventStaffGrant.objects.get(event=row, user=user, revoked_at__isnull=True)


def test_assigned_speaker_can_check_in_at_that_event_and_nothing_else():
    row, staff, member = _setup("spk-door")
    other = event(row.makerspace, title="Other")
    assert not event_authority.can(member, row, CHECK_IN)
    assign_speaker(row, actor=staff, user=member, grant_check_in=True)
    assert event_authority.can(member, row, CHECK_IN)
    assert not event_authority.can(member, row, EDIT_DETAILS)
    assert not event_authority.can(member, other, CHECK_IN)
    assert not event_authority.can_manage_grants(member, row)


def test_claimed_invitation_gives_check_in():
    row, staff, _ = _setup("spk-door-claim")
    claimant = account("spk-door-claimant")
    _, url = invite_speaker(row, actor=staff, name="Guest", grant_check_in=True)
    claim_speaker(unquote(url.split("#token=", 1)[1]), actor=claimant)
    assert event_authority.can(claimant, row, CHECK_IN)


def test_removing_the_speaker_ends_the_access_it_gave():
    row, staff, member = _setup("spk-door-remove")
    speaker = assign_speaker(row, actor=staff, user=member, grant_check_in=True)
    remove_speaker(speaker, actor=staff)
    assert not event_authority.can(member, row, CHECK_IN)
    assert _grant(row, member).permissions == []
    assert not EventGrantEntitlement.objects.filter(speaker=speaker, revoked_at__isnull=True).exists()


def test_access_lapses_when_the_event_ends():
    row, staff, member = _setup("spk-door-ended")
    assign_speaker(row, actor=staff, user=member, grant_check_in=True)
    now = timezone.now()
    Event.objects.filter(pk=row.pk).update(starts_at=now - timedelta(hours=3), ends_at=now - timedelta(hours=1))
    row.refresh_from_db()
    assert not event_authority.can(member, row, CHECK_IN)


def test_revoking_the_grant_on_the_team_tab_withdraws_the_speaker_access():
    row, staff, member = _setup("spk-door-revoke")
    speaker = assign_speaker(row, actor=staff, user=member, grant_check_in=True)
    revoke_grant(_grant(row, member), actor=staff)
    speaker.refresh_from_db()
    assert not event_authority.can(member, row, CHECK_IN)
    assert speaker.grants_check_in is False and speaker.removed_at is None


def test_access_granted_by_hand_survives_the_speaker_removal():
    row, staff, member = _setup("spk-door-manual")
    speaker = assign_speaker(row, actor=staff, user=member, grant_check_in=True)
    grant = _grant(row, member)
    EventGrantEntitlement.objects.create(grant=grant, event=row, makerspace=row.makerspace,
                                         source_kind="manual", permissions=[CHECK_IN], created_by=staff)
    remove_speaker(speaker, actor=staff)
    assert event_authority.can(member, row, CHECK_IN)


@pytest.mark.parametrize("separately", [None, True])
def test_a_team_tab_edit_keeps_speaker_check_in_tied_to_the_role(separately):
    row, staff, member = _setup(f"spk-door-edit-{separately}")
    speaker = assign_speaker(row, actor=staff, user=member, grant_check_in=True)
    update_permissions(_grant(row, member), actor=staff, permissions=[CHECK_IN, EDIT_DETAILS],
                       check_in_separately=separately)
    remove_speaker(speaker, actor=staff)
    assert event_authority.can(member, row, CHECK_IN) is bool(separately)
    assert event_authority.can(member, row, EDIT_DETAILS)
