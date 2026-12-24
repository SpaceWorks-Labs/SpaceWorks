"""backend-B09-r5 F1: a credential that opens names asks for the personal-data window, like a name page."""

import inspect
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import pii_presentation

WINDOW, NONE = "window", "no window"
# One row per credential or link that may open names later, without the holder passing a name page.
CREDENTIALS = [
    # (credential, decision, code that decides it, why)
    ("event station PIN: reveal", WINDOW, "apps.events.views_checkin_station_admin:EventStationRevealView.post",
     "the PIN opens the whole roster, names and badge photos"),
    ("event station PIN: rotate or create", WINDOW, "apps.events.views_checkin_station_admin:EventStationRotateView.post",
     "the answer carries the new PIN"),
    ("report subscription: create", WINDOW, "apps.operations.views_report_schedules:ReportScheduleListCreateView.perform_create",
     "files with names are mailed out later"),
    ("report subscription: change", WINDOW, "apps.operations.views_report_schedules:ReportScheduleDetailView.patch",
     "may change the report or its recipients"),
    ("report subscription: run now", WINDOW, "apps.operations.views_report_schedules:ReportScheduleRunNowView.post",
     "builds a file at once"),
    ("report subscription: later runs and mail", WINDOW, "apps.operations.report_schedule_services:_skip_reason",
     "a superadmin's schedule builds and mails nothing once the window is shut, as an export job"),
    ("report subscription: file link", WINDOW, "apps.operations.serializers_report_schedules:ReportDeliverySerializer.get_download_url",
     "the link downloads the file"),
    ("analytics database login: create and rotate", WINDOW, "apps.analytics.services:_set_login",
     "the password reads member names and emails when the space shows them"),
    ("analytics member-details switch on", WINDOW, "apps.analytics.services:update", "opens names to the login"),
    ("analytics embedded dashboard link", WINDOW, "apps.analytics.services:embed", "only while member details are on"),
    ("kiosk session work package", WINDOW, "apps.hardware_requests.kiosk_online_commands:work_package",
     "the borrower's name is left blank without a window"),
    ("kiosk station PIN", NONE, "apps.makerspaces.station_views_admin:KioskStationRevealView.post",
     "the PIN alone shows no person; a name needs an operator's own login, judged as the work package above"),
    ("adapter kiosk key", NONE, "apps.devices.services_adapter_kiosk:start",
     "answers only the name of the member who is at the machine with their own card"),
    ("space display link", NONE, "apps.presence.display_state:paired_state",
     "shows the anonymous public audience only"),
    ("staff access token", NONE, "apps.apiclients.views_tokens:AccessTokenListCreateView",
     "acts as its owner, so every request meets the owner's window"),
    ("booking calendar feed", NONE, "apps.bookings.views_feed:PublicBookingFeedView", "the owner's own reservations"),
    ("shift and combined calendar feeds", NONE, "apps.events.views_calendar_feeds_r2:PublicCombinedFeedView",
     "the owner's own entries"),
    ("maintenance calendar feed", NONE, "apps.maintenance.calendar_feed", "machine names and task text, no person fields"),
]


def _code(path):
    module, _, name = path.partition(":")
    found = import_module(module)
    for part in filter(None, name.split(".")):
        found = getattr(found, part)
    return inspect.getsource(found)


@pytest.mark.parametrize("credential,decision,path,why", CREDENTIALS, ids=[row[0] for row in CREDENTIALS])
def test_every_credential_is_decided_as_the_table_says(credential, decision, path, why):
    source = _code(path)
    asks = "require_pii_access(" in source or "pii_visible(" in source
    assert asks == (decision == WINDOW) and why


@pytest.fixture
def shut():
    with patch.object(pii_presentation, "pii_visible", return_value=False):
        yield


def _refused(call):
    with pytest.raises(PermissionDenied) as caught:
        call()
    assert caught.value.detail["code"] == "pii_access_required"


@pytest.mark.parametrize("view_name,service", [("EventStationRevealView", "reveal"), ("EventStationRotateView", "rotate")])
def test_station_pin_is_not_handed_out_without_a_window(shut, view_name, service):
    from apps.events import views_checkin_station_admin as views

    event = SimpleNamespace(makerspace_id=4, makerspace=None)
    request = SimpleNamespace(user=object(), data={"current_password": "x", "create_only": False})
    serializer = SimpleNamespace(is_valid=lambda **_: True, validated_data=request.data)
    with patch.object(views, "_manageable_event", return_value=event), patch.object(views, "require_space_wide"), \
            patch.object(views, "StationRevealSerializer", return_value=serializer), \
            patch.object(views, "StationRotateSerializer", return_value=serializer), \
            patch.object(views, service) as issue:
        _refused(lambda: getattr(views, view_name)().post(request, 1))
    issue.assert_not_called()


def test_analytics_login_is_not_created_without_a_window(shut):
    from apps.analytics import services

    scope = SimpleNamespace(platform=False, makerspace=SimpleNamespace(pk=4))
    with patch.object(services, "_require_available"):
        _refused(lambda: services.create_login(scope, object()))
        _refused(lambda: services.rotate_login(scope, object()))


def test_a_report_schedule_stops_while_its_creator_has_no_window(shut):
    from apps.operations import report_schedule_services as services

    schedule = SimpleNamespace(filters={}, format="csv", created_by=object(), makerspace_id=4, makerspace=None)
    definition = SimpleNamespace(platform_only=False, exportable=True, schedulable=True, allowed_formats=("csv",),
                                 required_action="view_reports")
    with patch.object(services, "_source_skip_reason", return_value=""), \
            patch.object(services.rbac, "can", return_value=True), \
            patch("apps.admin_api.permissions.active_user", return_value=True):
        assert services._skip_reason(schedule, definition) == "creator_lacks_action"


def test_a_report_file_link_needs_a_window(shut):
    from apps.operations import serializers_report_schedules as serializers

    delivery = SimpleNamespace(object_key="k", expires_at=None, created_at=None, reach="",
                               schedule=SimpleNamespace(makerspace_id=4, report_key="none"))
    request = SimpleNamespace(user=object())
    with patch.object(serializers, "reach_matches", return_value=True), \
            patch.object(serializers, "signed_download_url", return_value="link") as link:
        assert serializers.ReportDeliverySerializer(context={"request": request}).get_download_url(delivery) is None
    link.assert_not_called()
