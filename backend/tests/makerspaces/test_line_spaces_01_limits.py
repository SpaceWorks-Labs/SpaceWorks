from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import ValidationError

from apps.makerspaces import limits, limits_check, limits_reservations, limits_usage, loan_context_generations
from apps.makerspaces.models import Makerspace


@pytest.mark.django_db
def test_storage_charge_reads_the_limit_from_the_locked_row():
    space = Makerspace.objects.create(name="Storage limits", slug="storage-limit-recheck")
    Makerspace.objects.filter(pk=space.pk).update(resource_limit_overrides={"storage": 0})

    with pytest.raises(ValidationError) as refusal:
        limits_usage.add_storage(space, 1)

    assert (refusal.value.status_code, refusal.value.detail["code"]) == (400, "limit_reached")
    space.refresh_from_db()
    assert space.storage_bytes_used == 0


def test_rotate_loan_generation_accepts_a_one_shot_domain_iterable():
    generations = loan_context_generations.new_generations()
    space = SimpleNamespace(loan_context_generations=generations, save=Mock())
    loan_context_generations.rotate(space, iter(("bookings",)))

    assert space.loan_context_generations["bookings"] != generations["bookings"]
    assert space.loan_context_generations["events"] == generations["events"]
    space.save.assert_called_once_with(update_fields=["loan_context_generations"])


def test_plan_event_quota_uses_the_number_new_to_the_month(monkeypatch):
    space = SimpleNamespace(pk=1)
    plan = Mock()
    configured = Mock()
    monkeypatch.setattr("apps.managed_hosting.enforcement.check_monthly", plan)
    monkeypatch.setattr("apps.managed_hosting.space_quotas.check_space_quota", configured)
    monkeypatch.setattr(limits, "resource_limit", lambda *_: None)
    limits_check.check_quota(space, "events", adding=1, monthly_adding=0)
    configured.assert_called_once_with(space, "events_monthly", adding=0)
    plan.assert_called_once_with(space, "events_monthly", adding=0)


def test_notification_quota_keeps_fanout_available_when_the_plan_lookup_fails(monkeypatch):
    space = SimpleNamespace(pk=1)
    monkeypatch.setattr(limits_reservations, "_platform_limit_reached", lambda *_: False)
    plan = Mock(side_effect=RuntimeError("plan unavailable"))
    monkeypatch.setattr("apps.managed_hosting.enforcement.monthly_refusal", plan)
    assert limits_reservations.reserve_notification_quota(space, "sms") is True
    plan.assert_called_once_with(space, "sms_monthly")
