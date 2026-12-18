import pytest
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_sources import source_eligible
from apps.event_reimbursements import claim_workflow
from apps.event_reimbursements.queue_notices import work_count
from tests.accounts.account_factories import make_staff
from .helpers import submitted, decision_data
from .conftest import cmd

pytestmark = pytest.mark.django_db(transaction=True)


def test_submitted_and_appealed_claim_reaches_current_reviewers(world, monkeypatch, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    second = make_staff(world.space, username="replacement-finance")
    claim, _, line_id = submitted(world, monkeypatch)
    notices = NotificationEnvelope.objects.filter(source_kind="event.reimbursement.queue", event="reimbursement.claim_submitted")
    assert set(notices.values_list("recipient_id", flat=True)) == {world.manager.pk, second.pk}
    assert notices.count() == 2
    assert work_count(world.programme.pk, "claim_submitted") == 1
    assert world.owner.pk not in set(notices.values_list("recipient_id", flat=True))
    claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=claim.pk,
        data=decision_data(world, claim, line_id, 6000, outcome="partially_approved"))
    claim.refresh_from_db()
    data = cmd(claim.version, current_revision=claim.current_revision_id, statement="Private appeal")
    claim_workflow.appeal(event_id=world.event.pk, actor=world.owner, request=world.member_session, data=data)
    claim_workflow.appeal(event_id=world.event.pk, actor=world.owner, request=world.member_session, data=data)
    appeals = NotificationEnvelope.objects.filter(source_kind="event.reimbursement.queue", event="reimbursement.claim_appealed")
    assert set(appeals.values_list("recipient_id", flat=True)) == {world.manager.pk, second.pk}
    assert appeals.count() == 2
    assert work_count(world.programme.pk, "claim_appealed") == 1
    assert source_eligible(notices.first()) is False  # the submitted revision is obsolete
    # Revoked standing is never retained as retry authority.
    second.is_active = False
    second.save(update_fields=["is_active"])
    assert source_eligible(appeals.get(recipient=second)) is False
    assert source_eligible(appeals.get(recipient=world.manager)) is True


@pytest.mark.parametrize("disabled", [None, "events", "event_reimbursements"])
def test_award_notice_command_admits_private_save_without_leaking_its_scope(world, disabled):
    from apps.audit.models import AuditLog
    from apps.encryption.events_admission import EventsAdmissionRequired, effective_grant, strict_scope
    from apps.event_reimbursements import award_workflow
    from apps.event_reimbursements.request_models import GrantRequest
    from apps.makerspaces.guards import SurfaceOff
    from .helpers import requested

    grant = requested(world)
    world.pool.refresh_from_db()
    data = cmd(grant.version, expected_award_version=None, expected_pool_version=world.pool.version,
        outcome="award", amount_minor=10000, currency="INR", reason_code="need_based")

    def decide():
        return award_workflow.decide(request=world.finance, event_id=world.event.pk,
                                    request_id=grant.pk, data=data)

    if disabled:
        modules = list(world.space.enabled_modules)
        world.space.enabled_modules = [key for key in modules if key != disabled]
        world.space.save(update_fields=["enabled_modules"])
        counts = (AuditLog.objects.count(), NotificationEnvelope.objects.count())
        with strict_scope(fresh=True):
            with pytest.raises(SurfaceOff) as refused:
                decide()
            assert (refused.value.status_code, str(refused.value.detail["code"])) == (404, "module_disabled")
            assert str(refused.value.detail["module"]) == disabled
            assert effective_grant() is None
        grant.refresh_from_db()
        assert grant.state == "requested"
        assert (AuditLog.objects.count(), NotificationEnvelope.objects.count()) == counts
        world.space.enabled_modules = modules
        world.space.save(update_fields=["enabled_modules"])

    with strict_scope(fresh=True):
        result = decide()
        assert result["state"] == "awarded"
        assert effective_grant() is None
        private = GrantRequest.objects.get(pk=grant.pk)
        with pytest.raises(EventsAdmissionRequired) as refused:
            _ = private.origin
        assert (refused.value.status_code, refused.value.code) == (500, "events_admission_required")
    grant.refresh_from_db()
    assert grant.state == "awarded"
    assert GrantRequest.objects.filter(pk=grant.pk).count() == 1
