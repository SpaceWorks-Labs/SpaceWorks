"""backend-B09-r5 F1: a credential that opens names asks for the personal-data window, like a name page."""

import inspect
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import pii_presentation

WINDOW, NONE = "window", "no window"
HOLDER = "space staff only for a report with names (decision 2337)"
# One row per credential or link that may open names later, without the holder passing a name page.
CREDENTIALS = [
    # (credential, decision, code that decides it, why)
    ("event station PIN: reveal", WINDOW, "apps.events.views_checkin_station_admin:EventStationRevealView.post",
     "the PIN opens the whole roster, names and badge photos"),
    ("event station PIN: rotate or create", WINDOW, "apps.events.views_checkin_station_admin:EventStationRotateView.post",
     "the answer carries the new PIN"),
    ("report subscription: create", HOLDER, "apps.operations.views_report_schedules:ReportScheduleListCreateView.perform_create",
     "files with names are mailed out later"),
    ("report subscription: change", HOLDER, "apps.operations.views_report_schedules:ReportScheduleDetailView.patch",
     "may change the report or its recipients"),
    ("report subscription: run now", HOLDER, "apps.operations.views_report_schedules:ReportScheduleRunNowView.post",
     "builds a file at once"),
    ("report subscription: later runs and mail", HOLDER, "apps.operations.report_schedule_services:_skip_reason",
     "a superadmin who is not space staff: paused, nothing built or mailed"),
    ("report subscription: file link", WINDOW, "apps.operations.serializers_report_schedules:ReportDeliverySerializer.get_download_withheld",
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
    ("chat room or webhook: create", WINDOW, "apps.admin_api.views_notification_destinations:NotificationDestinationListView.post",
     "messages carry names and e-mails; a version 2 webhook does not"),
    ("chat room or webhook: change", WINDOW, "apps.admin_api.views_notification_destinations:NotificationDestinationDetailView.put",
     "same; switching it off is open"),
    ("signed webhook: new secret", WINDOW, "apps.admin_api.views_notification_destination_secret:NotificationDestinationRotateSecretView.post",
     "version 1 sends the message text"),
    ("space chat and mail server settings", WINDOW, "apps.admin_api.views_makerspaces:MakerspaceDetailView.update",
     "a new chat id, webhook, token or mail server receives names"),
    ("channel settings and sender", WINDOW, "apps.integrations.notification_api_channels:ChannelSettingsView.patch",
     "the sender account sees messages"),
    ("channel test", WINDOW, "apps.integrations.notification_api_delivery:ContractTestView.post",
     "tests a delivery route"),
    ("Slack installation", WINDOW, "apps.integrations.notification_slack_views:SlackInstallStartView.post",
     "connects a workspace; the callback needs its state"),
    ("Mattermost and Discord installation", WINDOW, "apps.integrations.notification_slack_views:ChatInstallationView.post",
     "connects a workspace"),
    ("chat room test", WINDOW, "apps.integrations.delivery_views:DeliveryTestView.post",
     "tests a room; the e-mail test goes to the tester only"),
    ("Telegram test alert", WINDOW, "apps.integrations.views:TelegramTestAlertView.post",
     "tests the space's room"),
    ("own SMS and WhatsApp sender settings", WINDOW, "apps.integrations.messaging.views_settings:MessagingSettingsView.patch",
     "the sender account sees numbers and messages"),
    ("own sender test", WINDOW, "apps.integrations.messaging.views_test:MessagingTestView.post",
     "tests that sender"),
    ("API client: create", WINDOW, "apps.admin_api.api_client_views:ApiClientListCreateView.create",
     "participant and booking scopes answer with names"),
    ("API client: change", WINDOW, "apps.admin_api.api_client_views:ApiClientDetailView.perform_update",
     "same; revoking is open"),
    ("API client: new secret", WINDOW, "apps.admin_api.api_client_views:ApiClientRotateSecretView.post",
     "same"),
    ("approved API key request", NONE, "apps.apiclients.key_request_decisions:approve",
     "issues the legacy scope only, which answers no names"),
    ("staff mail recipients", NONE, "apps.admin_api.views_notification_recipients:NotificationRecipientsView",
     "only the space's own staff; a superadmin is never one"),
    ("recipient rules", NONE, "apps.admin_api.views_recipient_rules:NotificationRecipientRulesView",
     "same staff only"),
    ("adapter push webhook", NONE, "apps.devices.views_adapter_push:AdapterWebhookView",
     "ids, types and command names only"),
    ("Grafana public dashboard link", WINDOW, "apps.analytics.grafana_live:embed",
     "names while member details are on"),
    ("Grafana rendered dashboard", WINDOW, "apps.analytics.grafana_live:render",
     "same"),
    ("Grafana dashboards: save", WINDOW, "apps.analytics.grafana_services:update",
     "creates the public links"),
    ("backup download link", NONE, "apps.backup.views_archives:BackupDownloadUrlView",
     "owner decision #111 Q2: a backup is taken without a window"),
    ("backup archive download", NONE, "apps.backup.views_archives:BackupArchiveDownloadView",
     "owner decision #111 Q2"),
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
    asks = any(call in source for call in ("require_pii_access(", "pii_visible(", "require_window(",
                                          "require_for_scopes(", "require_for_change(",
                                          "require_window_for_names("))
    assert asks == (decision == WINDOW) and why
    assert any(call in source for call in ("require_holder(", "paused_reason(")) == (decision == HOLDER)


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


def test_a_report_file_link_needs_a_window(shut):
    from apps.operations import serializers_report_schedules as serializers

    delivery = SimpleNamespace(object_key="k", expires_at=None, created_at=None, reach="",
                               schedule=SimpleNamespace(makerspace_id=4, report_key="none"))  # unknown report: names
    request = SimpleNamespace(user=object())
    with patch.object(serializers, "reach_matches", return_value=True), \
            patch.object(serializers, "signed_download_url", return_value="link") as link:
        assert serializers.ReportDeliverySerializer(context={"request": request}).get_download_url(delivery) is None
    link.assert_not_called()
