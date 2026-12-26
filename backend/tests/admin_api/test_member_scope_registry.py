"""backend-B15 (decision 2188): a new staff handler that names a member takes a scope step or a reasoned exemption.

`member_scope_walk` reads the handlers; `member_scope_exempt` holds the reasons. No database is used.
"""
import pytest

from tests.admin_api import member_scope_samples as samples
from tests.admin_api import member_scope_walk as walk
from tests.admin_api.member_scope_exempt import EXEMPT, UNREVIEWED, WIDER

FIXED = (
    "admin_api.views_community_minors.MinorProfileListView.get",
    "admin_api.views_community_minors.MinorClearView.post",
    "admin_api.views_community_minors.MinorConsentRecordView.get",
    "admin_api.views_community_minors.GuardianConsentRevokeView.post",
    "admin_api.views_membership_erasure_import.ImportedMemberListView.get",
    "admin_api.views_guest_passes.GuestPassListView.get",
    "admin_api.views_guest_passes.GuestPassRevokeView.post",
    "admin_api.views_guest_passes.GuestPassDeskSaleView.post",
    "admin_api.views_invitation_requests.InvitationRequestListView.get",
    "admin_api.views_machine_service_files.MachineServiceFileUrlView.get",
    "admin_api.views_machine_service_files.MachineServiceFileDeleteView.delete",
    "admin_api.views_machine_access.MachineAccessView.get",
    "admin_api.views_machine_access.MachineAccessRevokeView.post",
    "admin_api.views_memberships.MembershipRoleAssignView.patch",
    # unit-scope-2: whole-space settings, staff rows and machine records.
    "admin_api.views_archive_requests.MakerspaceArchiveRequestListCreateView.post",
    "admin_api.views_archive_requests.MakerspaceArchiveRequestWithdrawView.post",
    "admin_api.views_domain_verification.MakerspaceVerifyDomainView.post",
    "admin_api.views_email_templates_space.EmailTemplateDetailView.patch",
    "admin_api.views_email_templates_space.EmailTemplateListView.get",
    "admin_api.views_email_templates_space.EmailTemplateResetView.post",
    "admin_api.views_email_templates_types.MachineTypeEmailTemplateDetailView.patch",
    "admin_api.views_email_templates_types.MachineTypeEmailTemplateResetView.post",
    "admin_api.views_integration_health.IntegrationHealthView.get",
    "admin_api.views_machine_job_board.JobSettingsView.put",
    "admin_api.views_machine_operators.MachineOperatorsView.get",
    "admin_api.views_machine_service_printer.MachineServiceTypedManualUsageView.get",
    "admin_api.views_machine_type_policy.MachineTypePolicyView.put",
    "admin_api.views_machine_type_pricing.MachineTypePricingDetailView.put",
    "admin_api.views_machines_actions.MachineUsageView.get",
    "admin_api.views_makerspace_images.MakerspaceCoverImageView.delete",
    "admin_api.views_makerspace_images.MakerspaceCoverImageView.post",
    "admin_api.views_makerspace_images.MakerspaceCoverImageView.put",
    "admin_api.views_makerspace_images.MakerspaceLogoImageView.delete",
    "admin_api.views_makerspace_images.MakerspaceLogoImageView.post",
    "admin_api.views_makerspace_images.MakerspaceLogoImageView.put",
    "admin_api.views_memberships.MembershipListCreateView.post",
    "admin_api.views_modules.ModuleInstallView.post",
    "admin_api.views_modules.ModuleUninstallView.post",
    "admin_api.views_notification_destination_secret.NotificationDestinationRotateSecretView.post",
    "admin_api.views_notification_destinations.NotificationDestinationDetailView.delete",
    "admin_api.views_notification_destinations.NotificationDestinationDetailView.put",
    "admin_api.views_notification_destinations.NotificationDestinationListView.post",
    "admin_api.views_notification_rules.NotificationRulesView.patch",
    "admin_api.views_security_settings.SecuritySettingLockView.delete",
    "admin_api.views_security_settings.SecuritySettingLockView.put",
    "admin_api.views_security_settings.SecuritySettingsView.get",
    "admin_api.views_security_settings.SecuritySettingsView.patch",
    "admin_api.views_setup_areas.MakerspaceSetupAreasView.post",
    "admin_api.views_space_packs.SpacePackView.post",
    "admin_api.views_user_access.ResetUserPasswordView.post",
    "admin_api.views_walk_in.WalkInMemberCreateView.post",
    "groupings.eligibility_views.EligibilityAreaView.put",
    "managed_hosting.views_space.SpaceInvoiceCheckoutView.post",
    "managed_hosting.views_space.SpaceInvoiceListView.patch",
    # unit-scope-wider-4 (decision 2301): access, loan records, shared set-up and prices.
    "admin_api.api_client_views.ApiClientRotateSecretView.post",
    "admin_api.views_space_email_test.MakerspaceEmailTestView.post",
    "bookings.views_broadcasts.BookingBroadcastActionView.post",
    "bookings.views_staff_grants.BookingStaffGrantDetailView.patch",
    "bookings.views_staff_grants.BookingStaffGrantListView.get",
    "bookings.views_staff_grants.BookingStaffGrantRevokeView.post",
    "bookings.views_staff_grants.BookingStaffInviteListView.get",
    "bookings.views_staff_grants.BookingStaffInviteListView.post",
    "bookings.views_staff_grants.BookingStaffInviteRedeemView.post",
    "bookings.views_staff_grants.BookingStaffInviteRevokeView.post",
    "events.views_staff_grants.EventStaffGrantDetailView.patch",
    "events.views_staff_grants.EventStaffGrantListView.get",
    "events.views_staff_grants.EventStaffGrantRevokeView.post",
    "events.views_staff_grants.EventStaffInviteListView.get",
    "events.views_staff_grants.EventStaffInviteListView.post",
    "events.views_staff_grants.EventStaffInviteRedeemView.post",
    "events.views_staff_grants.EventStaffInviteRevokeView.post",
    "evidence.views.EvidenceDetailView",
    "evidence.views_retention.EvidenceRetentionPolicyView.patch",
    "hardware_requests.timeline_views.InventoryChainOfCustodyView.get",
    "hardware_requests.timeline_views.RequestTimelineView.get",
    "machines.views_consumable_profiles.TemplateApplyView.post",
    "machines.views_consumable_profiles.TemplateDetailView.delete",
    "machines.views_consumable_profiles.TemplateListView.post",
    "machines.views_consumable_profiles.TypeConsumableDetailView.delete",
    "machines.views_consumable_profiles.TypeConsumableDetailView.patch",
    "machines.views_consumable_profiles.TypeConsumablesView.post",
    "machines.views_intake.MachineTypeIntakeView.put",
    "machines.views_materials.MaterialDetailView.delete",
    "machines.views_materials.MaterialDetailView.patch",
    "machines.views_materials.MaterialListView.post",
    "machines.views_type_setup.TypeBookingDefaultsApplyView.post",
    "machines.views_type_setup.TypeSetupView.patch",
    # unit-scope-wider-3 round 2 (decisions 2296, 2325): what the machines of every unit share.
    "devices.views_adapter_media_staff.AdapterConfigVersionsView.post",
    "devices.views_adapter_push.AdapterTypeProfileView.put",
    "devices.views_adapter_push.AdapterWebhookRotateView.post",
    "devices.views_adapter_push.AdapterWebhookView.delete",
    "devices.views_adapter_push.AdapterWebhookView.put",
    "devices.views_integrations.TypeIntegrationDetailView.delete",
    "devices.views_integrations.TypeIntegrationDetailView.patch",
    "devices.views_integrations.TypeIntegrationListView.post",
    "devices.views_printers.PrinterBindingListView.post",
    # unit-scope-wider-6 F4, F5 (decision 2304): scans by account id, and names of colleagues.
    "admin_api.views_machines_actions.MachineErrorLogView.get",
    "admin_api.views_qr_history.AssetQrHistoryView.get",
    "admin_api.views_qr_history.ProductQrHistoryView.get",
    "operations.views_containers.ContainerHistoryView.get",
    "operations.views_saved_views.SavedViewDetailView.get",
    "operations.views_saved_views.SavedViewListCreateView.get",
    # unit-scope-wider-6 F1 to F3 (decisions 2296, 2343): who may print or use a machine, for every unit.
    "admin_api.views_machine_access.MachineOpenAccessView.patch",
    "admin_api.views_machine_public_queue.PublicPrinterQueueView.post",
    "admin_api.views_machine_quiz.MachineQuizView.patch",
    # unit-scope-wider-3 round 3: a machine type, its documents, its session limit, and saved pointer positions.
    "admin_api.views_machine_session_settings.MachineTypeSessionSettingsView.put",
    "admin_api.views_machine_types.MachineTypeDetailView.patch",
    "admin_api.views_machine_types.MachineTypeListCreateView.post",
    "devices.views_adapter_admin_more.AdapterPoseListView.delete",
    "devices.views_adapter_admin_more.AdapterPoseListView.put",
    "machines.views_type_setup.TypeDocumentDetailView.delete",
    "machines.views_type_setup.TypeDocumentPresignView.post",
    "machines.views_type_setup.TypeDocumentsView.post",
    # unit-scope-wider-5 round 2 F3: the count plan, pre-ticked technicians and kiosk stations.
    "maintenance.repairs.views_contacts.TechnicianDefaultsView.post",
    "operations.views_stocktake_discipline.StocktakeScheduleListView.post",
    "operations.views_stocktake_discipline.StocktakeScheduleDetailView.patch",
    "operations.views_stocktake_discipline.StocktakeScheduleDetailView.delete",
    "makerspaces.station_views_admin.KioskStationListCreateView.post",
    "makerspaces.station_views_admin.KioskStationDetailView.delete",
    "makerspaces.station_views_admin.KioskStationRevealView.post",
    "makerspaces.station_views_admin.KioskStationRotateView.post",
    # sensitive routes (decision 2375): shared hours of an organization, names in lists, and a setting that is a secret.
    "bookings.views_organization_hours.OrganizationHoursBankView.patch",
    "bookings.views_organization_hours.OrganizationHoursLedgerView.post",
    "devices.views_shelf.ShelfCheckDetailView.get",
    "devices.views_shelf.ShelfCheckListView.get",
    "integrations.messaging.views_settings.MessagingSettingsView.get",
)


@pytest.fixture(scope="module")
def unscoped():
    return set(walk.unscoped_member_handlers())


def test_every_unscoped_member_handler_has_a_reason(unscoped):
    listed = {key for keys in EXEMPT.values() for key in keys}
    missing = sorted(unscoped - listed)
    assert not missing, (
        "These staff handlers name a member and reach no unit-scope step. Narrow them with "
        f"apps.makerspaces.member_unit_scope, or add them to member_scope_exempt with a reason: {missing}")


def test_no_listed_handler_is_unread():
    """A handler nobody has read is a question, not an exemption (unit-scope-wider-6 F6)."""
    assert not UNREVIEWED.split()
    assert not WIDER.split()


def test_the_fixed_handlers_keep_their_scope_step(unscoped):
    listed = {key for keys in EXEMPT.values() for key in keys}
    assert not sorted(set(FIXED) & (unscoped | listed))
    reached = {key for view in set(walk._views(walk.get_resolver())) for key, _, _ in walk._handlers(view)}
    assert not sorted(set(FIXED) - reached), "a renamed handler left this list behind"


@pytest.mark.parametrize("name,expected", [
    ("InheritedHandler", "InheritedHandler.post"),
    ("HookBesideOwnHandler", "HookBesideOwnHandler.post"),
    ("OtherWords", "OtherWords.post"),
    ("function_view", "function_view"),
])
def test_the_walk_sees_a_member_however_the_view_is_written(name, expected):
    view = getattr(samples, name)
    view = getattr(view, "cls", view)
    assert f"tests.admin_api.member_scope_samples.{expected}" in walk.unscoped_handlers_of(view)


def test_the_walk_accepts_a_narrowed_sample_and_reaches_staff_routes_outside_admin():
    assert walk.unscoped_handlers_of(samples.Narrowed) == []
    seen = {view.__module__ for view in walk._views(walk.get_resolver())}
    assert any(module.startswith("apps.integrations.") for module in seen)
