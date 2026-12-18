"""Exact additional callback/verb contracts, reviewed independently of HTTP/profiling.

Authority: fixed_roles/test_role_access_matrix.py (217), AGENTS inventory ownership,
INVARIANTS Presence identity (:2884), Shop ownership (:9468-9520), settings and
API-client management. FILTER denotes an action-scoped lookup, not a license
to return an empty list without its base action (593). No path-prefix inference.
"""

# (module, class, methods, clauses). Explicit verbs: inherited/new verbs never
# acquire coverage silently. The matrix asserts that every exact key is live.
ROWS = (
    # The outer gate admits machine/printing staff. The control also exercises the
    # built-in printer type scope, including refusal before that type is assigned.
    ("apps.admin_api.views_machine_public_queue", "PublicPrinterQueueView", "GET POST",
     (("any", ("manage_machines", "manage_printing")), ("machine", ("manage_machines",)))),
    # Staff can read and change their own screen preference in a space where they hold standing.
    ("apps.presence.views_screen_privacy", "StaffScreenPrivacyView", "GET PATCH", (("standing_only", ()),)),
    # Reviewed loans admit either handover action. The selected action also scopes the returned queue.
    ("apps.hardware_requests.queue_views", "ActiveLoansView", "GET",
     (("any", ("return_request", "issue_request")),)),
    # Decision 1552 (453cb0a50): gate_local_any_action admits either action and answers 403 to standing staff holding neither;
    # the source deriver no longer sees it. backend/apps/bookings/views_included_hours.py:55-59, admin_api/permissions.py:104-112
    ("apps.bookings.views_included_hours", "MemberIncludedHoursView", "GET",
     (("any", ("manage_bookings", "manage_members")),)),
    # 1290 sweep: an award decision admits either finance or event review authority; backend/apps/event_reimbursements/http.py:59-76 and award_workflow.py:48-54
    ("apps.event_reimbursements.views_admin", "AwardDecisionView", "POST",
     (("any", ("manage_events", "view_finance")),)),
    # 1290 sweep: the reviewed recommendation branch independently requires event review authority; backend/apps/event_reimbursements/views_admin.py:83-88 and claim_workflow.py:167-172
    ("apps.event_reimbursements.views_admin", "ClaimReviewView", "POST", (("grant", ("manage_events",)),)),
    # 1290 sweep (decision 1472, 05c5a2b99): the To-Buy item detail answers 403 to standing staff holding none of its stream actions;
    # machine-type scope still conceals rows. The source deriver no longer sees the gate (it moved into `get_object`);
    # backend/apps/procurement/views_items.py:158-168
    ("apps.procurement.views_items", "ToBuyDetailView", "GET PATCH DELETE",
     (("filter", ("edit_inventory", "manage_makerspace", "manage_printing")),)),
    # INVARIANTS :4444: MANAGE_MACHINES is the base; machine-type links narrow rows.
    ("apps.admin_api.views_machine_sessions", "MachineSessionListView", "GET", (("all", ("manage_machines",)),)),
    # 1290 sweep: retain the machine action and require the separate settings delegation for a changed value; backend/apps/admin_api/views_machine_session_settings.py:26-34,46-60
    ("apps.admin_api.views_machine_session_settings", "MachineTypeSessionSettingsView", "PUT",
     (("all", ("manage_machines",)), ("settings_authority", ("machines", "sessions.max_minutes")))),
    ("apps.admin_api.views_categories", "CategoryListCreateView", "GET", (("all", ("view_inventory",)),)),
    ("apps.admin_api.views_categories", "CategoryListCreateView", "POST", (("all", ("edit_inventory",)),)),
    ("apps.admin_api.views_categories", "CategoryDetailView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.admin_api.views_categories", "CategoryDetailView", "PATCH DELETE", (
        ("filter", ("view_inventory",)), ("all", ("edit_inventory",)))),
    ("apps.admin_api.views_inventory_products", "InventoryQuantityAdjustmentView", "POST", (
        ("filter", ("view_inventory",)), ("all", ("edit_inventory",)))),
    ("apps.admin_api.views_assets", "InventoryAssetListView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.admin_api.views_assets", "InventoryAssetStatusActionView", "POST", (
        ("filter", ("view_inventory",)), ("all", ("edit_inventory",)))),
    ("apps.admin_api.views_inventory_images", "InventoryProductImageView", "POST PUT DELETE", (
        ("filter", ("view_inventory",)), ("all", ("edit_inventory",)))),
    ("apps.admin_api.views_qr_history", "ProductQrHistoryView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.admin_api.views_qr_history", "AssetQrHistoryView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.admin_api.api_client_views", "ApiClientListCreateView", "GET POST", (("all", ("manage_makerspace",)),)),
    ("apps.admin_api.api_client_views", "ApiClientDetailView", "GET PATCH DELETE", (("all", ("manage_makerspace",)),)),
    ("apps.admin_api.api_client_views", "ApiClientRotateSecretView", "POST", (("all", ("manage_makerspace",)),)),
    ("apps.presence.views_staff", "PresenceRosterView", "GET", (("all", ("manage_members",)),)),
    ("apps.presence.views_staff", "StaffPresenceStartView", "POST", (("all", ("manage_members",)),)),
    ("apps.presence.views_staff", "StaffPresenceEndView", "POST", (("all", ("manage_members",)),)),
    ("apps.presence.views_staff", "PresencePrivacyView", "GET PATCH", (("all", ("manage_makerspace",)),)),
    ("apps.shop.views_staff_catalogue", "ShopProductListView", "GET", (("filter", ("view_shop",)),)),
    ("apps.shop.views_staff_catalogue", "ShopProductListView", "POST", (("filter", ("manage_shop",)),)),
    ("apps.shop.views_staff_catalogue", "ShopProductDetailView", "GET", (("filter", ("view_shop",)),)),
    ("apps.shop.views_staff_catalogue", "ShopProductDetailView", "PATCH DELETE", (("filter", ("manage_shop",)),)),
    ("apps.shop.views_staff_catalogue", "ShopVariantDetailView", "DELETE", (("filter", ("manage_shop",)),)),
    ("apps.shop.views_staff_catalogue", "ShopVariantStockView", "POST", (("filter", ("manage_shop",)),)),
    ("apps.shop.views_staff_catalogue", "ShopMovementListView", "GET", (("filter", ("view_shop",)),)),
    ("apps.shop.views_staff_catalogue", "ShopSettingsView", "GET", (("filter", ("view_shop",)),)),
    ("apps.shop.views_staff_pos", "ShopPosQuoteView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_pos", "ShopPosSaleView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_pos", "ShopMemberLookupView", "GET", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_pos", "ShopCashSessionListView", "GET POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_pos", "ShopCashSessionCloseView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_pos", "ShopCashSessionConfirmView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_pos", "ShopReportView", "GET", (("filter", ("manage_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderListView", "GET", (("filter", ("view_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderDetailView", "GET", (("filter", ("view_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderReadyView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderMovePickupView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderCollectView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderTakePaymentView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderCancelView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderReturnView", "POST", (("filter", ("manage_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderReceiptView", "GET", (("filter", ("view_shop",)),)),
    ("apps.shop.views_staff_orders", "ShopOrderReceiptView", "POST", (("filter", ("sell_shop",)),)),
    ("apps.shop.views_event_offers", "ShopEventOfferListView", "GET", (("filter", ("view_shop",)),)),
    ("apps.shop.views_event_offers", "ShopEventOfferDetailView", "PUT", (("filter", ("manage_shop",)),)),
)

ADDITIONAL_POLICY = {(module + "." + cls, method): clauses
                     for module, cls, methods, clauses in ROWS for method in methods.split()}
assert len(ADDITIONAL_POLICY) == sum(len(methods.split()) for _, _, methods, _ in ROWS), "Duplicate policy key"
from tests.census.role_contracts_r3_census_D07 import POLICY as R3_POLICY  # noqa: E402
assert not ADDITIONAL_POLICY.keys() & R3_POLICY.keys(), "Duplicate reviewed policy (R3)"
ADDITIONAL_POLICY.update(R3_POLICY)
from tests.census.role_contracts_r4_census_D07 import POLICY as R4_POLICY  # noqa: E402
assert not ADDITIONAL_POLICY.keys() & R4_POLICY.keys(), "Duplicate reviewed policy (R4)"
ADDITIONAL_POLICY.update(R4_POLICY)
from tests.census.role_contracts_r5_census_D07 import POLICY as R5_POLICY  # noqa: E402
assert not ADDITIONAL_POLICY.keys() & R5_POLICY.keys(), "Duplicate reviewed policy (R5)"
ADDITIONAL_POLICY.update(R5_POLICY)

# Hand-built page responses use the repository's pagination contract even when
# an APIView's schema annotates only the list element (AGENTS pagination rule).
MANUAL_PAGES = frozenset({
    # 1290 sweep: require a nonempty page of owned charges with the live pagination envelope; backend/apps/payments/views_area_queue.py:103-111
    ("apps.payments.views_area_queue.AreaQueueListView", "GET"),
    # 1290 sweep: require the documented nonempty judge page and its pagination envelope; backend/apps/events/judging/views_scoring.py:59-78
    ("apps.events.judging.views_scoring.AssignmentList", "GET"),
    # 1290 sweep: require a nonempty repair-job page with count and results; backend/apps/maintenance/repairs/views_staff.py:52-65
    ("apps.maintenance.repairs.views_staff.MyRepairJobsView", "GET"),
    # 1290 sweep: require the documented staff card panel's nonempty pagination envelope; backend/apps/makerspaces/member_card_admin_views.py:71-91 and frontend/src/features/staff/panels/MemberCardsPanel.test.tsx:66-71
    ("apps.makerspaces.member_card_admin_views.MemberCardListView", "GET"),
    # 1290 sweep: staff-card holders come in a paginator envelope with live rows; backend/apps/card_designs/views_staff_cards.py:36-61
    ("apps.card_designs.views_staff_cards.StaffCardListView", "GET"),
    # 1290 sweep: require the real nonempty results envelope for manually paginated list serializers; backend/apps/admin_api/views_machine_bookings.py:87-92 and backend/apps/id_programmes/views_cards.py:52-55
    ("apps.admin_api.views_machine_bookings.MachineBookingListView", "GET"),
    ("apps.id_programmes.views_cards.ProgrammeCardListView", "GET"),
    ("apps.admin_api.views_machine_sessions.MachineSessionListView", "GET"),
    ("apps.inventory.views_consumables.ConsumableListView", "GET"),  # 1290 sweep: check the nonempty paginator envelope with its count and results; backend/apps/inventory/views_consumables.py:76-89
    ("apps.shop.views_staff_catalogue.ShopProductListView", "GET"),
    ("apps.shop.views_staff_catalogue.ShopMovementListView", "GET"),
    ("apps.shop.views_staff_orders.ShopOrderListView", "GET"),
    ("apps.shop.views_staff_pos.ShopCashSessionListView", "GET"),
})
