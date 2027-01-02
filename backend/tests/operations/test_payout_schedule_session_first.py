"""A scheduled report that holds payout money refuses a device for its session first (224c/226g), so the device never
learns a role, a switch or a module from the answer. The same rule as the accounting export."""
import pytest
from django.utils import timezone

from apps.accounts.models_devices import DeviceRefreshFamily
from apps.accounts.models_reauthentication import ReauthenticationSession
from apps.accounts.reauthentication import versions
from apps.operations import report_schedule_services, views_report_schedules
from apps.operations.models import ReportDelivery, ReportSchedule
from tests.l5_local.helpers import setup, staff
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db
PAYOUT, PLAIN = "prizes-owed", "most-lent"
REFUSED = (403, "full_session_required")


def _device(person, space):
    """A device that has just confirmed its password: only the kind of session is left to refuse."""
    client = client_for(person, space, True)
    family = DeviceRefreshFamily.objects.get(user=person)
    ReauthenticationSession.objects.create(session_id=f"device:{family.pk}", user=person, surface="member",
                                           auth_time=timezone.now(), **versions(person))
    return client


def _reports(space, on):
    space.enabled_modules = sorted({*(space.enabled_modules or [])} - {"reports"} | ({"reports"} if on else set()))
    space.save(update_fields=["enabled_modules", "updated_at"])


def _answer(response):
    return response.status_code, response.data.get("code")


@pytest.fixture
def world():
    space, manager, _payer = setup("payout-schedule", "finance.ledger")
    area = staff("payout-schedule", space, "inventory_manager")
    return space, manager, _device(manager, space), _device(area, space)


@pytest.mark.parametrize("reports_on", [True, False])
def test_every_device_gets_one_answer_for_a_new_payout_schedule(world, reports_on):
    space, _manager, *devices = world
    _reports(space, reports_on)
    url = f"/api/v1/admin/makerspaces/{space.pk}/report-schedules"
    for body in ({"report_key": PAYOUT, "cadence": "daily", "recipient_emails": ["a@example.org"]}, {"report_key": PAYOUT}):
        assert [_answer(device.post(url, body, format="json")) for device in devices] == [REFUSED] * 2
    assert not ReportSchedule.objects.exists()
    assert _answer(devices[1].post(url, {"report_key": PLAIN}, format="json")) != REFUSED


@pytest.mark.parametrize("reports_on", [True, False])
@pytest.mark.parametrize("key, step, method, body", [
    (PAYOUT, "", "patch", {"cadence": "monthly"}),
    (PLAIN, "", "patch", {"report_key": PAYOUT}),
    (PAYOUT, "/run-now", "post", {}),
    (PAYOUT, "/take-over", "post", {}),
])
def test_a_device_is_refused_before_it_learns_that_reports_are_off(world, reports_on, key, step, method, body):
    space, manager, device, _area = world
    row = ReportSchedule.objects.create(makerspace=space, report_key=key, format="csv", cadence="weekly",
                                        next_run_at=timezone.now(), created_by=manager)
    _reports(space, reports_on)
    url = f"/api/v1/admin/report-schedules/{row.pk}"
    assert _answer(getattr(device, method)(url + step, body, format="json")) == REFUSED
    row.refresh_from_db()
    assert (row.report_key, row.cadence) == (key, "weekly")
    missing = getattr(device, method)(f"/api/v1/admin/report-schedules/{row.pk + 999}{step}", body, format="json")
    assert _answer(missing) != REFUSED  # a schedule that is not there is told as such


def _plain_schedule(space, manager):
    return ReportSchedule.objects.create(makerspace=space, report_key=PLAIN, format="csv", cadence="weekly",
                                         next_run_at=timezone.now(), created_by=manager)


@pytest.fixture
def no_outside_calls(monkeypatch):
    for name, answer in (("store_report_object", None), ("signed_download_url", ""), ("_send", [])):
        monkeypatch.setattr(report_schedule_services, name, lambda *a, answer=answer, **k: answer)


@pytest.mark.parametrize("step", ["/run-now", "/take-over"])
def test_a_report_name_in_the_body_of_a_bodyless_change_counts_for_nothing(world, no_outside_calls, step):
    space, manager, device, _area = world
    _reports(space, True)
    row = _plain_schedule(space, manager)
    url = f"/api/v1/admin/report-schedules/{row.pk}{step}"
    plain = _answer(device.post(url, {}, format="json"))
    assert plain != REFUSED
    assert _answer(device.post(url, {"report_key": PAYOUT}, format="json")) == plain
    row.refresh_from_db()
    assert (row.report_key, row.cadence) == (PLAIN, "weekly")


def test_run_now_skips_a_schedule_that_names_another_report_by_the_time_it_is_locked(world, no_outside_calls, monkeypatch):
    space, manager, device, _area = world
    _reports(space, True)
    row = _plain_schedule(space, manager)
    real = views_report_schedules.run_schedule

    def changed_in_between(schedule_id, **kwargs):
        ReportSchedule.objects.filter(pk=schedule_id).update(report_key=PAYOUT)
        return real(schedule_id, **kwargs)

    monkeypatch.setattr(views_report_schedules, "run_schedule", changed_in_between)
    response = device.post(f"/api/v1/admin/report-schedules/{row.pk}/run-now", {}, format="json")
    assert _answer(response) == (409, "report_schedule_skipped")
    assert not ReportDelivery.objects.filter(schedule=row).exists()
    due = row.next_run_at
    row.refresh_from_db()
    assert (row.last_run_at, row.next_run_at) == (None, due)
