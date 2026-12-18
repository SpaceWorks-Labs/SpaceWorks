"""D15 (decision 626): a "warn" stage form tells the participant once per action and event version; a "block" tells nobody."""
import pytest
from django.db import transaction

from apps.core.lock_order import lock_domain_parent
from apps.events.models import Event
from apps.events.staged_forms.definition_models import EventStageForm
from apps.events.staged_forms.guards import require_complete_locked
from apps.integrations.models_contract import NotificationEnvelope
from apps.payments.event_payouts.errors import PayoutError

from .test_coverage_guard import subject  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_notifications]


def guard(participant, action="claim_submit"):
    with transaction.atomic():
        rows = lock_domain_parent((participant.event.makerspace_id,), Event.objects.all(), role="lock_only", strength="update")
        rows.get(pk=participant.event.pk)
        return require_complete_locked(participant, action)


def warnings(participant):
    return list(NotificationEnvelope.objects.filter(source_kind="event.stage_warning", event="stage_form.incomplete_warning")
                .values_list("event", "recipient_id"))


def test_a_warn_form_tells_the_participant_once_and_a_block_or_ignored_form_none(subject, settings):  # noqa: F811
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    participant, definition = subject
    EventStageForm.objects.filter(pk=definition.pk).update(missed_action="block")
    with pytest.raises(PayoutError) as refused:
        guard(participant)
    assert str(refused.value.detail["code"]) == "stage_incomplete"
    assert warnings(participant) == []
    EventStageForm.objects.filter(pk=definition.pk).update(missed_action="none")
    assert guard(participant)["warning_stage_form_ids"] == []
    assert warnings(participant) == []
    EventStageForm.objects.filter(pk=definition.pk).update(missed_action="warn")
    result = guard(participant)
    assert result["ready"] and result["warning_stage_form_ids"] == [definition.pk]
    assert warnings(participant) == [("stage_form.incomplete_warning", participant.owner_member_id)]
    guard(participant)  # the same action at the same event version is deduplicated
    assert warnings(participant) == [("stage_form.incomplete_warning", participant.owner_member_id)]
