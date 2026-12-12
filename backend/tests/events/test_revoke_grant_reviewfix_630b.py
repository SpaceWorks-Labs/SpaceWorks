"""REVIEWFIX-630-B F5: revoking an events staff grant is audited, and the loss notice means authority was lost (605a/628)."""
import pytest

from apps.audit.models import AuditLog
from apps.events import services_staff_grants
from apps.events.contributions.models_roles import EventGrantEntitlement
from apps.events.models import EventStaffGrant
from tests.accounts.account_factories import make_staff
from tests.events.test_grant_revoke_replay_r36_cx11a import grants  # noqa: F401  (fixture)

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def notices(world, grant):
    return AuditLog.objects.filter(makerspace=world.space, action="account.authority_notice_queued",
        meta__event="staff_role_revoked", meta__subject_id=str(grant.pk)).count()


def test_no_loss_notice_while_another_entitlement_keeps_the_authority(grants):
    world = grants
    services_staff_grants.revoke_grant(world.grant, actor=world.actor)
    world.grant.refresh_from_db()
    assert world.grant.permissions == ["publish_schedule"]
    assert notices(world, world.grant) == 0
    assert AuditLog.objects.filter(makerspace=world.space, action="event.staff_grant_manual_revoked").count() == 1


def test_loss_notice_is_sent_once_when_the_person_really_loses_authority(grants):
    world = grants
    other = make_staff(world.space, username="r630b-sole", role_slug="inventory_manager")
    grant = EventStaffGrant.objects.create(event=world.grant.event, makerspace=world.space, user=other,
        granted_by=world.actor, permissions=["check_in"])
    EventGrantEntitlement.objects.create(event=grant.event, makerspace=world.space, grant=grant,
        source_kind="manual", permissions=["check_in"], created_by=world.actor)
    services_staff_grants.revoke_grant(grant, actor=world.actor)
    services_staff_grants.revoke_grant(grant, actor=world.actor)  # exact replay: silent
    grant.refresh_from_db()
    assert grant.permissions == []
    assert notices(world, grant) == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.staff_grant_manual_revoked",
        target_id=str(grant.pk)).count() == 1


def audits(world, grant):
    return AuditLog.objects.filter(makerspace=world.space, action="event.staff_grant_manual_revoked",
        target_id=str(grant.pk)).count()


def test_revoking_a_grant_without_any_manual_entitlement_is_audited_once_and_notified_once(grants):
    world = grants
    other = make_staff(world.space, username="r630b-nomanual", role_slug="inventory_manager")
    grant = EventStaffGrant.objects.create(event=world.grant.event, makerspace=world.space, user=other,
        granted_by=world.actor, permissions=["check_in"])
    for _ in range(2):
        services_staff_grants.revoke_grant(grant, actor=world.actor)
    assert audits(world, grant) == 1
    assert notices(world, grant) == 1


def test_revoke_with_only_another_live_source_is_refused_without_audit_or_notice(grants):
    from rest_framework.exceptions import ValidationError
    from apps.events.contributions.models_roles import EventRoleAssignment
    world = grants
    other = make_staff(world.space, username="r630b-rolebased", role_slug="inventory_manager")
    grant = EventStaffGrant.objects.create(event=world.grant.event, makerspace=world.space, user=other,
        granted_by=world.actor, permissions=["publish_schedule"])
    role = EventRoleAssignment.objects.create(event=grant.event, makerspace=world.space, member=other,
        role="volunteer", state="approved", approved_by=world.actor, delegated_permissions=["publish_schedule"])
    EventGrantEntitlement.objects.create(event=grant.event, makerspace=world.space, grant=grant,
        source_kind="role", role_assignment=role, permissions=["publish_schedule"], created_by=world.actor)
    with pytest.raises(ValidationError):
        services_staff_grants.revoke_grant(grant, actor=world.actor)
    grant.refresh_from_db()
    assert grant.permissions == ["publish_schedule"]
    assert audits(world, grant) == 0 and notices(world, grant) == 0


def test_editing_a_grant_to_empty_sends_one_loss_notice_and_a_later_revoke_sends_none(grants):
    world = grants
    other = make_staff(world.space, username="r630b-edit-empty", role_slug="inventory_manager")
    grant = EventStaffGrant.objects.create(event=world.grant.event, makerspace=world.space, user=other,
        granted_by=world.actor, permissions=["check_in"])
    EventGrantEntitlement.objects.create(event=grant.event, makerspace=world.space, grant=grant,
        source_kind="manual", permissions=["check_in"], created_by=world.actor)
    services_staff_grants.update_permissions(grant, actor=world.actor, permissions=[])
    services_staff_grants.update_permissions(grant, actor=world.actor, permissions=[])
    services_staff_grants.revoke_grant(grant, actor=world.actor)
    grant.refresh_from_db()
    assert grant.permissions == []
    assert notices(world, grant) == 1
