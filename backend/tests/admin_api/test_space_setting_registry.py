"""unit-scope-3 r2 F1 (decisions 2252, 2321): a write to what holds for the whole space asks for the whole space.

`space_setting_walk` reads the handlers; OPEN holds the reviewed ones that do not ask, each under its reason.
The walk proves that the check is in the code a handler runs, not that every branch meets it: that is what the HTTP
tests of each route are for. The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
from django.urls import include, path
from rest_framework.generics import CreateAPIView
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import gate_local_action
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.payments.models import MakerspaceBillingSettings
from tests.admin_api import member_scope_walk
from tests.admin_api import space_setting_walk as walk
from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, SPACE, forbids, limits, refused, three,
)

OPEN = {
    "changes staff or one member, and is narrowed to the people the actor reaches": """
        accounts.views_staff_invitations.StaffInvitationResendView.post
        accounts.views_staff_invitations.StaffInvitationRevokeView.post
        admin_api.views_member_scope.MemberMachineScopeView.put
        admin_api.views_user_access.ResetUserPasswordView.post
        admin_api.views_memberships.MembershipRoleAssignView.patch
        admin_api.views_users.MembershipRevokeView.delete
        admin_api.views_users.StaffListCreateView
        shop.views_staff_orders.ShopOrderCancelView.post
        shop.views_staff_orders.ShopOrderReturnView.post
        """,
    "area work on shared records: an item, loan, count, job, purchase, vendor or incident (decision 963)": """
        devices.views_printers.PrinterBindingListView.post
        devices.views_printers.PrinterJobApplyView.post
        devices.views_printers.PrinterJobListView.post
        hardware_requests.renewal_views.StaffLoanRenewView.post
        maintenance.incidents.views.IncidentActionDetailView.patch
        maintenance.incidents.views.IncidentActionListView.post
        maintenance.incidents.views.IncidentDetailView.patch
        maintenance.incidents.views.IncidentListView.post
        maintenance.views_work_orders.WorkOrderAssignView.post
        operations.views_stocktake.StocktakeApplyAdjustmentsView.post
        operations.views_stocktake.StocktakeApproveView.post
        operations.views_stocktake_cancel.StocktakeCancelView.post
        procurement.views_items.ToBuyDetailView
        procurement.views_items.ToBuyDetailView.delete
        procurement.views_items.ToBuyDetailView.patch
        procurement.views_items.ToBuyListCreateView.post
        procurement.views_move.ToBuyMoveToInventoryView.post
        procurement.views_move.ToBuyMoveToPrintingView.post
        procurement.views_move.ToBuyRefillConsumableView.post
        procurement.views_receipts.ToBuyReceiptDeleteView.delete
        procurement.views_receipts.ToBuyReceiptListCreateView.post
        procurement.views_receipts.ToBuyReceiptPresignView.post
        procurement.views_vendors.ToBuyMarkBoughtView.post
        procurement.views_vendors.VendorDetailView.patch
        procurement.views_vendors.VendorListCreateView.post
        """,
    "a saved list or report: what it shows follows the reach of whoever opens or receives it (2204, 2228)": """
        operations.views_report_export_jobs.ReportExportJobCreateView.post
        operations.views_report_export_jobs.ReportExportJobDownloadView.post
        operations.views_report_export_jobs.ReportExportJobTicketView.post
        operations.views_report_schedules.ReportScheduleDetailView.delete
        operations.views_report_schedules.ReportScheduleDetailView.patch
        operations.views_report_schedules.ReportScheduleListCreateView
        operations.views_report_schedules.ReportScheduleRunNowView.post
        operations.views_report_views.SavedReportViewDetailView.patch
        operations.views_report_views.SavedReportViewListCreateView.post
        operations.views_saved_views.SavedViewDetailView.delete
        operations.views_saved_views.SavedViewDetailView.patch
        operations.views_saved_views.SavedViewListCreateView.post
        """,
    "changes nothing: a preview, or a test message to the person themselves": """
        admin_api.views_email_templates_space.EmailTemplatePreviewView.post
        evidence.views_retention.EvidenceRetentionPreviewView.post
        integrations.messaging.views_test.MessagingTestView.post
        integrations.reminder_views.ReminderPreviewView.post
        """,
    "the person's own choice, visit, loan, report or membership": """
        hardware_requests.renewal_views.MemberLoanRenewView.post
        maintenance.incidents.views.MemberIncidentView.post
        makerspaces.views_self_service.MemberLeaveView.post
        presence.views.PresencePreferenceView.patch
        presence.views.PresenceRenewView.post
        presence.views_screen_privacy.StaffScreenPrivacyView.patch
        """,
    "the person's own account, sign-in or profile; the space's actions are only read, for the answer or a refusal": """
        accounts.passkeys.views.PasskeyAuthenticateVerifyView.post
        accounts.passkeys.views.PasskeyDetailView.delete
        accounts.passkeys.views.PasskeyRegisterVerifyView.post
        accounts.views_account_deletion.AccountDeletionView.post
        accounts.views_claim.ClaimRedemptionView.post
        accounts.views_device.DeviceLoginView.post
        accounts.views_device_passkey.DevicePasskeyLoginView.post
        accounts.views_github.GithubBrowserCallbackView.post
        accounts.views_github_native.GithubNativeLoginView.post
        accounts.views_hosted_idp.HostedIdpExchangeView.post
        accounts.views_login.LoginView.post
        accounts.views_mfa.MFAConfirmView.post
        accounts.views_mfa.MFAVerifyView.post
        accounts.views_oidc_browser.OidcBrowserCallbackView.post
        accounts.views_phone.PhoneLoginConfirmView.post
        accounts.views_profile.MeView.patch
        accounts.views_refresh.RefreshView.post
        accounts.views_registration.MemberSignUpView.post
        accounts.views_security_alerts.SecurityAlertNotMeView.post
        accounts.views_security_alerts.SecurityAlertSignInView.post
        accounts.views_social_login.AppleSocialLoginView.post
        accounts.views_social_login.GoogleSocialLoginView.post
        accounts.views_social_login.OidcSocialLoginView.post
        accounts.views_staff_invitations.StaffInvitationAcceptView.post
        accounts.views_walk_in_contact.WalkInContactConfirmView.post
        makerspaces.account_profile_views.AccountHandleView.delete
        makerspaces.account_profile_views.AccountHandleView.post
        makerspaces.profile_legacy_aliases.LegacyHandleView.delete
        makerspaces.profile_legacy_aliases.LegacyHandleView.post
        makerspaces.profile_legacy_aliases.LegacyProfileView.put
        """,
    "a signed call by a device or a payment provider, not by staff": """
        devices.views_adapter_more.AdapterJobReportView.post
        devices.views_integrations.DeviceIntegrationJobReportView.post
        devices.views_printer_protocol.DevicePrinterResultView.post
        managed_hosting.views_space.RazorpayHostingCallbackView.post
        managed_hosting.views_space.StripeHostingCallbackView.post
        """,
    "a request that the platform administrator decides": """
        admin_api.api_key_request_views.ApiKeyRequestListCreateView
        """,
    "the right comes from the organization, which is never limited to a unit": """
        hosting_requests.views_staff.OrganizationHostingInvitationCancelView.post
        """,
}


def test_every_open_setting_write_has_a_reason():
    listed = {key for keys in OPEN.values() for key in keys.split()}
    missing = sorted(set(walk.open_setting_writes()) - listed)
    assert not missing, (
        "These staff writes ask for manage_makerspace or save a setting of the space, and never ask for the whole "
        f"space. Call member_unit_scope.require_space_wide, or add them to OPEN with a reason: {missing}")
    reached = {key for view in set(walk.views(walk.get_resolver()))
               for key, _parts, _hooks in member_scope_walk._handlers(view)}
    assert not sorted(listed - reached), "a renamed or removed handler left this list behind"


class OpenWrite(APIView):
    """The billing route as it was."""

    def _space(self, request, makerspace_id):
        return gate_local_action(request.user, rbac.Action.MANAGE_MAKERSPACE, None, field="pk", pk=makerspace_id)

    def get(self, request, makerspace_id):
        self._space(request, makerspace_id)

    def patch(self, request, makerspace_id):
        self._space(request, makerspace_id)


class OtherAction(APIView):
    """A settings row saved behind an area's own action."""

    def put(self, request, makerspace_id):
        MakerspaceBillingSettings.objects.update_or_create(makerspace_id=makerspace_id)


class Asks(OpenWrite):
    def patch(self, request, makerspace_id):
        space = self._space(request, makerspace_id)
        require_space_wide(request.user, space.pk, rbac.Action.MANAGE_MAKERSPACE)


class HandsOver(CreateAPIView):
    """The handler only documents the route; the framework runs `create`."""

    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def create(self, request, makerspace_id):
        gate_local_action(request.user, rbac.Action.MANAGE_MAKERSPACE, None, field="pk", pk=makerspace_id)


class HandsOverAndAsks(HandsOver):
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def create(self, request, makerspace_id):
        gate_local_action(request.user, rbac.Action.MANAGE_MAKERSPACE, None, field="pk", pk=makerspace_id)
        require_space_wide(request.user, makerspace_id, rbac.Action.MANAGE_MAKERSPACE)


def _h6(request, space_id):
    require_space_wide(request.user, space_id, rbac.Action.MANAGE_MAKERSPACE)


def _h5(request, space_id):
    _h6(request, space_id)


def _h4(request, space_id):
    _h5(request, space_id)


def _h3(request, space_id):
    _h4(request, space_id)


def _h2(request, space_id):
    _h3(request, space_id)


def _h1(request, space_id):
    _h2(request, space_id)


class AsksFarAway(OpenWrite):
    """A check behind six helpers is somebody else's."""

    def patch(self, request, makerspace_id):
        self._space(request, makerspace_id)
        _h1(request, makerspace_id)


def _gate(user, space_id):
    return gate_local_action(user, rbac.Action.MANAGE_MAKERSPACE, None, field="pk", pk=space_id)


def _open(user, space_id):
    return _gate(user, space_id)


def _start(user, space_id):
    return _open(user, space_id)


class GatesFarAway(APIView):
    def post(self, request, makerspace_id):
        _start(request.user, makerspace_id)


@pytest.mark.parametrize("view,found", [
    (OpenWrite, ["OpenWrite.patch"]), (OtherAction, ["OtherAction.put"]), (Asks, []),
    (HandsOver, ["HandsOver.post"]), (HandsOverAndAsks, []),
    (AsksFarAway, ["AsksFarAway.patch"]), (GatesFarAway, ["GatesFarAway.post"]),
])
def test_the_walk_sees_an_open_write_however_it_is_gated(view, found):
    assert walk.open_setting_writes_of(view) == [f"{__name__}.{name}" for name in found]


def test_the_walk_reads_routes_outside_the_admin_path():
    routes = NS(url_patterns=[path("api/v1/integrations/", include([path("x/<int:makerspace_id>", OpenWrite.as_view())]))])
    assert list(walk.views(routes)) == [OpenWrite]


def test_stations_chat_texts_and_the_eraser_test_ask_for_the_whole_space(limits, monkeypatch):
    from apps.card_designs import views_image_adapter
    from apps.integrations import views_space_chat_templates as chat
    from apps.makerspaces import station_views_admin as stations
    station = NS(makerspace=SPACE, makerspace_id=7)
    monkeypatch.setattr(stations, "gate_local_action", lambda *args, **kwargs: station)
    monkeypatch.setattr(stations, "require_feature", lambda *args: None)
    monkeypatch.setattr(stations, "_managed_makerspace", lambda *args: SPACE)
    monkeypatch.setattr(chat, "require_action", lambda *args: None)
    monkeypatch.setattr(chat, "get_object_or_404", lambda *args, **kwargs: SPACE)
    monkeypatch.setattr(chat, "servable_queryset", lambda: None)
    monkeypatch.setattr(views_image_adapter, "_space", lambda *args: SPACE)
    read, write = NS(user=ACTOR, method="GET", data={}), NS(user=ACTOR, method="PATCH", data={})
    texts = chat.SpaceChatTemplateDetailView()
    assert stations._managed_station(ACTOR, 1) is station and texts._space(write, 7) is SPACE
    limits.narrow = {A.MANAGE_MAKERSPACE}
    assert stations._managed_station(ACTOR, 1, write=False) is station and texts._space(read, 7) is SPACE
    assert refused(stations._managed_station, ACTOR, 1)
    assert refused(stations.KioskStationListCreateView().post, write, 7)
    assert refused(texts._space, write, 7)
    assert refused(views_image_adapter.SpaceImageAdapterTestView().post, write, 7)


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_reads_stations_and_chat_texts_and_changes_none(settings):
    from cryptography.fernet import Fernet
    from django.urls import reverse
    from apps.makerspaces.models_stations import Station
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.EVENT_STATION_PIN_PEPPER = "test-only-independent-station-pepper"
    world, lead, boss, unlimit = three("us3-kiosk", "inventory.kiosk", modules=("notifications",))
    listing = reverse("admin-kiosk-station-list-create", kwargs={"makerspace_id": world.space.pk})
    texts = world.url("admin-chat-templates")
    body = {"name": "Desk", "kind": "scanner"}
    assert lead.get(listing).status_code == 200 and lead.get(texts).status_code == 200
    assert forbids(lead.post(listing, body, format="json")) and forbids(lead.post(texts, {}, format="json"))
    assert not Station.objects.filter(makerspace=world.space).exists()
    made = boss.post(listing, body, format="json")
    assert made.status_code == 201, made.content
    assert boss.post(texts, {}, format="json").status_code == 400  # past the gate, to the form
    unlimit()
    assert lead.post(listing, {**body, "name": "Door"}, format="json").status_code == 201
