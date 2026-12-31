"""Decision 2413: the staff who may issue hear once that an offline handover broke an issue rule."""
from types import SimpleNamespace

import pytest

from apps.audit.models import AuditLog
from apps.hardware_requests import replay_dispatch
from apps.hardware_requests.notification_outcomes import replay_unmet
from apps.hardware_requests.replayed_issue import collector
from apps.integrations.models_contract import NotificationEnvelope
from tests.hardware_requests.replay_helpers import replay_env  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def test_a_replayed_handover_that_broke_a_rule_tells_the_issuers_once(
        replay_env, settings, monkeypatch, django_capture_on_commit_callbacks):  # noqa: F811
    env = replay_env
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False

    def issued(**_kwargs):
        collector().add("waiver")
        return None, {"request_id": env.request.pk}

    monkeypatch.setattr(replay_dispatch.online, "dispatch_validated", issued)
    command = SimpleNamespace(operation_kind="reviewed_issue", evidence_id=None, predecessor=None)
    with django_capture_on_commit_callbacks(execute=True):
        replay_dispatch.dispatch(command, env.station, env.user, {"payload": {}})
    receipt = AuditLog.objects.get(action="kiosk.replay_unmet_rules")
    with django_capture_on_commit_callbacks(execute=True):
        replay_unmet(env.request, receipt)
    rows = NotificationEnvelope.objects.filter(event="kiosk_replay_unmet_rules")
    assert list(rows.values_list("recipient_id", "audience")) == [(env.user.pk, "staff")]
    assert env.request.requester_id not in rows.values_list("recipient_id", flat=True)
    assert rows.get().context == {"request_id": env.request.pk}
