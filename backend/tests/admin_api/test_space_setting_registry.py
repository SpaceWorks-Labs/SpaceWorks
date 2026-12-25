"""unit-scope-3 r2 F1 (decisions 2252, 2321): a write to what holds for the whole space asks for the whole space.

`space_setting_walk` reads the handlers; OPEN holds the reviewed ones that do not ask, each under its reason.
The walk proves that the check is in the code a handler runs, not that every branch meets it: that is what the HTTP
tests of each route are for. The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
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
        admin_api.views_users.StaffListCreateView
        hardware_requests.renewal_views.StaffLoanRenewView.post
        shop.views_staff_orders.ShopOrderCancelView.post
        shop.views_staff_orders.ShopOrderReturnView.post
        """,
    "area work on one item, count, job or report of a problem (decision 963)": """
        devices.views_printers.PrinterBindingListView.post
        devices.views_printers.PrinterJobApplyView.post
        devices.views_printers.PrinterJobListView.post
        maintenance.incidents.views.IncidentActionListView.post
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
        procurement.views_vendors.ToBuyMarkBoughtView.post
        """,
    "a saved list or report: what it shows follows the reach of whoever opens or receives it (2204, 2228)": """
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
    "the person's own choice": """
        presence.views_screen_privacy.StaffScreenPrivacyView.patch
        """,
    "a request or invitation that the platform administrator decides": """
        admin_api.api_key_request_views.ApiKeyRequestListCreateView
        hosting_requests.views_staff.MakerspaceHostingInvitationCancelView.post
        hosting_requests.views_staff.OrganizationHostingInvitationCancelView.post
        """,
}


def test_every_open_setting_write_has_a_reason():
    listed = {key for keys in OPEN.values() for key in keys.split()}
    missing = sorted(set(walk.open_setting_writes()) - listed)
    assert not missing, (
        "These staff writes ask for manage_makerspace or save a setting of the space, and never ask for the whole "
        f"space. Call member_unit_scope.require_space_wide, or add them to OPEN with a reason: {missing}")
    reached = {key for view in set(member_scope_walk._views(walk.get_resolver()))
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


@pytest.mark.parametrize("view,found", [
    (OpenWrite, ["OpenWrite.patch"]), (OtherAction, ["OtherAction.put"]), (Asks, []),
    (HandsOver, ["HandsOver.post"]), (HandsOverAndAsks, []),
])
def test_the_walk_sees_an_open_write_however_it_is_gated(view, found):
    assert walk.open_setting_writes_of(view) == [f"{__name__}.{name}" for name in found]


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
def test_a_limited_lead_reads_stations_and_chat_texts_and_changes_none():
    from django.urls import reverse
    from apps.makerspaces.models_stations import Station
    world, lead, boss, unlimit = three("us3-kiosk", "inventory.kiosk", modules=("notifications", "inventory"))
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
