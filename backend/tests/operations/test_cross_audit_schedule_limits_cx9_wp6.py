"""Real schedule creators enforce quota and recipient bounds before durable writes."""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.operations.models import ReportSchedule
from tests.inventory.test_creator_limit_concurrency_cx7 import callers
from tests.limits_0120.concurrency_helpers_cx7 import race_posts
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import retained
from tests.modules.test_switch_matrix_objects_rest_additional_support import reauthenticate
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.shop.test_native_shop_limits_cx7 import PASSWORD

pytestmark = [pytest.mark.django_db, pytest.mark.area_reports]


def proven(space, surface, settings, monkeypatch):
    """Creating a schedule asks for a recent proof of identity; an app gives one with its password and code."""
    pair = callers(space, surface, settings, monkeypatch)
    if surface != "browser":
        reauthenticate(pair[0], User.objects.get(username=f"{space.slug}-{surface}"), password=PASSWORD)
    return pair


def payload(count=1):
    return {"report_key": "most-lent", "format": "csv", "cadence": "weekly",
        "recipient_emails": [f"external{index}@example.test" for index in range(count)]}


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
def test_zero_last_slot_and_plus_one_schedule_quota_preserve_existing_access(surface, settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    space = live_space("wp6-schedule-quota", MODULE_KEYS)
    caller = proven(space, surface, settings, monkeypatch)[0]
    url = reverse("report-schedules", args=[space.pk])
    baseline = AuditLog.objects.count()
    for limit in (0, 1):
        space.resource_limit_overrides = {"scheduled_reports": limit}
        space.save(update_fields=["resource_limit_overrides"])
        if limit == 1:
            accepted = caller.post(url, payload(), format="json")
            assert accepted.status_code == 201, accepted.data
            schedule = ReportSchedule.objects.get(makerspace=space)
            assert (accepted.data["id"], schedule.report_key, schedule.recipient_emails) == (
                schedule.pk, "most-lent", ["external0@example.test"])
        before = list(ReportSchedule.objects.order_by("pk").values())
        audits = list(AuditLog.objects.order_by("pk").values())
        grants = retained({})
        with no_domain_writes():
            refused = caller.post(url, payload(), format="json")
        # ExtraQuotaReached uses DRF APIException: scalar details are strings.
        assert (refused.status_code, refused.json()["code"], refused.json()["limit"]) == (
            409, "scheduled_reports_quota_reached", str(limit))
        assert retained({}) == grants
        assert list(ReportSchedule.objects.order_by("pk").values()) == before
        assert list(AuditLog.objects.order_by("pk").values()) == audits
    # Reducing capacity never hides a retained schedule or prevents deactivation.
    space.resource_limit_overrides = {"scheduled_reports": 0}
    space.save(update_fields=["resource_limit_overrides"])
    listing = caller.get(url)
    assert (listing.status_code, [item["id"] for item in listing.data["results"]]) == (200, [schedule.pk])
    changed = caller.patch(reverse("report-schedule-detail", args=[schedule.pk]),
        {"is_active": False}, format="json")
    assert (changed.status_code, changed.data["is_active"]) == (200, False)
    assert ReportSchedule.objects.filter(makerspace=space).count() == 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[baseline:]) == [
        "report_schedule.created", "report_schedule.updated"]


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
def test_schedule_ten_external_recipients_succeed_and_eleventh_has_exact_field_error(
        surface, settings, monkeypatch):
    space = live_space("wp6-schedule-recipient-bound", MODULE_KEYS)
    caller = proven(space, surface, settings, monkeypatch)[0]
    url = reverse("report-schedules", args=[space.pk])
    accepted = caller.post(url, payload(10), format="json")
    assert (accepted.status_code, accepted.data["recipient_emails"]) == (201, payload(10)["recipient_emails"])
    rows = list(ReportSchedule.objects.order_by("pk").values())
    audits = list(AuditLog.objects.order_by("pk").values())
    grants = retained({})
    with no_domain_writes():
        refused = caller.post(url, payload(11), format="json")
    assert (refused.status_code, refused.json()) == (400, {
        "recipient_emails": ["Ensure this field has no more than 10 elements."]})
    assert refused.data["recipient_emails"][0].code == "max_length"
    assert retained({}) == grants
    assert list(ReportSchedule.objects.order_by("pk").values()) == rows
    assert list(AuditLog.objects.order_by("pk").values()) == audits


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
def test_two_schedule_creators_at_last_slot_have_one_exact_winner(surface, settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    space = live_space("wp6-schedule-contention", MODULE_KEYS)
    pair = proven(space, surface, settings, monkeypatch)
    space.resource_limit_overrides = {"scheduled_reports": 1}
    space.save(update_fields=["resource_limit_overrides"])
    baseline = AuditLog.objects.count()
    results = race_posts(pair, reverse("report-schedules", args=[space.pk]), [payload(), payload()])
    assert sorted(status for status, _body in results) == [201, 409]
    assert [(body["code"], body["limit"]) for status, body in results if status == 409] == [
        ("scheduled_reports_quota_reached", "1")]
    schedule = ReportSchedule.objects.get(makerspace=space)
    assert [body["id"] for status, body in results if status == 201] == [schedule.pk]
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[baseline:]) == [
        "report_schedule.created"]
