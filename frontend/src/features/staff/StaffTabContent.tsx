import { t } from "@lingui/core/macro";
import { LogoLoader } from "../../components/LogoLoader";
import { ModuleAnalytics } from "./panels/ModuleAnalytics";
import { capabilityOn } from "../../lib/features";
import { MyNotificationSettings } from "../notifications/MyNotificationSettings";
import { Suspense, type ReactNode } from "react";

import type { StaffAuthUser } from "../../lib/api";
import { featureEnabled } from "../../lib/features";
import { getStaffAccess, REFUND_SUBJECT_ACTIONS } from "./staffAccess";
import { ownsAreaCharges } from "./paymentAccess";
import { filterTabsByEnabledModules } from "./staffTabs";
import { AreaAllowances } from "./allowances/AreaAllowances";
import { PlatformSpaceBreadcrumb } from "./platformConsole/PlatformSpaceBreadcrumb";
import { StaffPlatformTabContent } from "./StaffPlatformTabContent";
import type { Makerspace } from "./panels/shared";
import { StaffPanelErrorBoundary } from "./StaffPanelErrorBoundary";
import { spacelessTabContent } from "./StaffSpacelessTabContent";
import { ConsumablesPanel, IncidentRegister, RepairsPanel, SchedulePanel } from "./StaffTabLoaders";
import { AllowedTabsContext } from "./areaOverview/allowedTabsContext";
import { ConsoleMemberActivity } from "./memberActivity/ConsoleMemberActivity";
import { ShopPanel, DonationsArea, RequestsHub } from "./StaffTabLoaders";
import { LimitedPeopleTab } from "./panels/LimitedPeoplePages";

import { PaymentsPanel, RefundQueue, FinancePanel, EventPayoutsSection, DevicesPanel, DashboardPanel, NotificationInbox, DirectLoans, Inventory, Ledger, MachinesPanel, EventsPanel, OrganizedEventsPanel, OrganizationAnalyticsPanel, BookingsPanel, MembersPanel, MemberCardsPanel, QrTools, RequestsPanel, OperationsReports, AuditLog, BulkImport, ScannerPanel, ContainersPanel, StocktakePanel, StockTransferPanel, ProcurementPanel, WarrantyPanel, AccountabilityPanel, Categories, NeedsFixTab, HandoverConsole } from "./StaffTabLoaders";

export function StaffTabContent({
  activeMakerspace,
  activeTab,
  progress,
  guestOnly,
  makerspaces,
  isSuperadmin,
  currentUser,
  onAuthRefresh,
  printingOnly,
  canChooseToBuyKind,
  canEditInventory,
  canIssueDirectLoan,
  canCollectServiceRequests,
  canUseToBuy,
  canManageQr,
  canManageMakerspace,
  canUseMemberCards,
  canManageMachines,
  isMachineOnly,
  canConfigureMachineTypes,
  canManageEvents,
  canManageBookings,
  canSeeHardware,
  canSeePrinting,
  canViewAudit,
  singleTenantLocked = false,
  lockedMakerspaceId,
  assignedRepairs = false,
}: {
  activeMakerspace?: Makerspace;
  activeTab: string;
  progress?: ReactNode;
  guestOnly: boolean;
  makerspaces: Makerspace[];
  isSuperadmin: boolean;
  currentUser: StaffAuthUser;
  onAuthRefresh: () => void;
  printingOnly: boolean;
  canChooseToBuyKind: boolean;
  canEditInventory: boolean;
  canIssueDirectLoan: boolean;
  canCollectServiceRequests: boolean;
  canUseToBuy: boolean;
  canManageQr: boolean;
  canManageMakerspace: boolean;
  canUseMemberCards: boolean;
  canManageMachines: boolean;
  isMachineOnly: boolean;
  canConfigureMachineTypes: boolean;
  canManageEvents: boolean;
  canManageBookings: boolean;
  canSeeHardware: boolean;
  canSeePrinting: boolean;
  canViewAudit: boolean;
  // Machines needs this for links; targetless organization panels need it as a mount gate.
  singleTenantLocked?: boolean;
  lockedMakerspaceId?: number;
  assignedRepairs?: boolean;
}) {
  // Platform pages, organization pages, assigned resources and the no-space message (StaffSpacelessTabContent.tsx).
  const spaceless = spacelessTabContent({ activeTab, activeMakerspace, makerspaces, isSuperadmin, currentUser, onAuthRefresh, singleTenantLocked, lockedMakerspaceId });
  if (spaceless !== null || !activeMakerspace) return spaceless;
  const makerspaceKey = activeMakerspace.id;
  // A platform superadmin has no membership row; inside a chosen space they hold every action (#115).
  const actorActions = isSuperadmin ? currentUser.superadmin_actions ?? []
    : currentUser.makerspaces.find((space) => space.id === makerspaceKey)?.actions ?? [];
  const switchedTabs = filterTabsByEnabledModules(getStaffAccess(actorActions, isSuperadmin, singleTenantLocked, isMachineOnly, false, false, currentUser.has_organizations !== false).allowedTabs, activeMakerspace, isSuperadmin ? undefined : actorActions, isSuperadmin);
  // Decision 2441: the workspace opens Repairs for whoever has an assigned order.
  const allowedTabs = assignedRepairs ? [...switchedTabs, "repairs"] : switchedTabs;
  const has = (action: string) => isSuperadmin || actorActions.includes(action);
  return (
    <StaffPanelErrorBoundary resetKey={`${makerspaceKey}:${activeTab}`}>
      <AllowedTabsContext.Provider value={allowedTabs}><Suspense fallback={<LogoLoader label={t`Loading panel`} />}>
      {/* #234 addendum 3(a): what is left of the limits this person manages; nothing when unlimited. */}
      {isSuperadmin && !singleTenantLocked ? <PlatformSpaceBreadcrumb spaceName={activeMakerspace.name} tab={activeTab} /> : null}
      <AreaAllowances key={`allowances:${makerspaceKey}`} makerspaceId={makerspaceKey} tab={activeTab} />
      <ConsoleMemberActivity key={`member-360:${makerspaceKey}`} makerspaceId={makerspaceKey} activeTab={activeTab} actions={actorActions} isSuperadmin={isSuperadmin} />
      {activeTab === "devices" && (isSuperadmin || currentUser.makerspaces.some(
        (space) => space.id === makerspaceKey && space.actions.includes("manage_devices"),
      )) && activeMakerspace.enabled_modules?.includes("devices") ? (
        <DevicesPanel key={makerspaceKey} makerspaceId={makerspaceKey} />
      ) : null}
      {activeTab === "dashboard" ? (
        <DashboardPanel key={makerspaceKey} makerspace={activeMakerspace} canManageMakerspace={canManageMakerspace} allowedTabs={allowedTabs} actions={actorActions} isSuperadmin={isSuperadmin} progress={progress} singleTenantLocked={singleTenantLocked} guestOnly={guestOnly} otherSpaces={isSuperadmin || singleTenantLocked ? [] : makerspaces.filter(space => space.id !== makerspaceKey && currentUser.makerspaces.some(entry => entry.id === space.id && entry.actions.length > 0 && entry.source !== "organization"))} />
      ) : null}
      {activeTab === "notifications" ? (
        <NotificationInbox key={makerspaceKey} makerspace={activeMakerspace} canManageMembers={has("manage_members")} />
      ) : null}
      {activeTab === "channels" && !isSuperadmin && actorActions.length > 0 ? <section className="desk-panel p-5">
        <h1 className="title-panel mb-4">{t`My notification channels`}</h1>
        <MyNotificationSettings key={makerspaceKey} makerspaceId={makerspaceKey} />
      </section> : null}
      {activeTab === "decisions" && allowedTabs.includes("decisions") ? <RequestsHub key={makerspaceKey} makerspace={activeMakerspace} allowedTabs={allowedTabs} guestOnly={guestOnly} singleTenantLocked={singleTenantLocked} /> : null}
      {activeTab === "requests" ? (
        <RequestsPanel
          key={makerspaceKey}
          makerspace={activeMakerspace}
          guestOnly={guestOnly}
          canSeeHardware={canSeeHardware}
          canViewAudit={canViewAudit}
        />
      ) : null}
      {activeTab === "inventory" ? (
        <Inventory
          key={makerspaceKey}
          makerspace={activeMakerspace}
          canViewAudit={canViewAudit}
          canUseToBuy={canUseToBuy}
          canEditInventory={canEditInventory}
        />
      ) : null}
      {activeTab === "needsfix" && canEditInventory ? <NeedsFixTab key={makerspaceKey} makerspace={activeMakerspace} /> : null}
      {activeTab === "categories" && canEditInventory ? <Categories key={makerspaceKey} makerspace={activeMakerspace} /> : null}      {activeTab === "machines" ? (
        <MachinesPanel
          key={makerspaceKey}
          makerspaceId={activeMakerspace.id}
          canManage={canManageMachines}
          publicSiteEnabled={activeMakerspace.public_site_enabled ?? false}
          enabledFeatures={activeMakerspace.enabled_features ?? []}
          canConfigureMachineTypes={canConfigureMachineTypes}
          maintenanceEnabled={capabilityOn(activeMakerspace, "machines.maintenance")}
          machineServiceEnabled={activeMakerspace.enabled_modules?.includes("machine_service") ?? false}
          machineBookingsEnabled={capabilityOn(activeMakerspace, "machines.time_booking") && Boolean(activeMakerspace.enabled_modules?.includes("bookings"))}
          printingEnabled={activeMakerspace.enabled_modules?.includes("machine_service") ?? false}
          reportsEnabled={activeMakerspace.enabled_modules?.includes("reports") ?? false}
          guestOnly={guestOnly}
          makerspaceSlug={activeMakerspace.slug}
          singleTenantLocked={singleTenantLocked}
          adapterConsole={has("manage_devices") && capabilityOn(activeMakerspace, "machines.integrations") && (activeMakerspace.enabled_modules?.includes("devices") ?? false)} printerAdapter={has("manage_devices") && ["devices", "machine_service"].every((key) => activeMakerspace.enabled_modules?.includes(key))}
          delegatedRecipientRulesEnabled={
            isMachineOnly &&
            (activeMakerspace.enabled_modules ?? []).includes("notifications") &&
            featureEnabled(
              activeMakerspace.enabled_features ?? [],
              "notifications.delegated_recipients",
            )
          }
        />
      ) : null}
      {activeTab === "events" && canManageEvents ? <EventsPanel key={makerspaceKey} enabledFeatures={activeMakerspace.enabled_features} enabledModules={activeMakerspace.enabled_modules} publicSiteEnabled={activeMakerspace.public_site_enabled ?? false} makerspaceId={activeMakerspace.id} /> : null}
      {activeTab === "organized" && !isSuperadmin ? <OrganizedEventsPanel /> : null}
      {activeTab === "organization-analytics" && !isSuperadmin && !singleTenantLocked ? (
        <OrganizationAnalyticsPanel makerspaces={makerspaces} />
      ) : null}
      {activeTab === "bookings" && canManageBookings ? <BookingsPanel key={makerspaceKey} makerspaceId={activeMakerspace.id} recurringEnabled={activeMakerspace.enabled_features?.includes("bookings.recurring")} publicSiteEnabled={activeMakerspace.public_site_enabled ?? false} /> : null}
      {activeTab === "members" && has("manage_members") ? (
        <MembersPanel
          key={makerspaceKey}
          makerspaceId={activeMakerspace.id}
          actorActions={actorActions}
          isSuperadmin={isSuperadmin}
          onAuthRefresh={onAuthRefresh}
          membershipEnabled={(activeMakerspace.enabled_modules ?? []).includes("membership")}
          presenceEnabled={(activeMakerspace.enabled_modules ?? []).includes("presence")} machinesEnabled={(activeMakerspace.enabled_modules ?? []).includes("machines")}
          canManageMakerspace={canManageMakerspace}
          canViewFinance={has("view_finance")}
          canRecordPayment={has("record_payment")}
          enabledFeatures={activeMakerspace.enabled_features ?? []}
          makerspaceSlug={activeMakerspace.slug}
          currentUserId={currentUser.id}
        />
      ) : null}
      {activeTab === "cards" && canUseMemberCards ? (
        <MemberCardsPanel key={makerspaceKey} makerspaceId={activeMakerspace.id} enabledFeatures={activeMakerspace.enabled_features ?? []} />
      ) : null}
      <LimitedPeopleTab activeTab={activeTab} makerspace={activeMakerspace} actions={actorActions} isSuperadmin={isSuperadmin} allowedTabs={allowedTabs} />
      {activeTab === "payments" && (has("view_finance") || has("record_payment") || ownsAreaCharges(actorActions)) ? <PaymentsPanel key={makerspaceKey} makerspaceId={activeMakerspace.id} makerspaceName={activeMakerspace.name} actorActions={actorActions} isSuperadmin={isSuperadmin} /> : null}
      {activeTab === "refunds" && allowedTabs.includes("refunds") ? <RefundQueue key={makerspaceKey} makerspaceId={activeMakerspace.id}
        makerspaceName={activeMakerspace.name} canEditPolicy={canManageMakerspace} enabledFeatures={activeMakerspace.enabled_features ?? []}
        canDecide={["manage_events", "manage_bookings", "manage_machines", "manage_members", "manage_makerspace", ...REFUND_SUBJECT_ACTIONS].some(has)} /> : null}
      {activeTab === "finance" && allowedTabs.includes("finance") ? <FinancePanel key={makerspaceKey} makerspace={activeMakerspace}
        canViewFinance={has("view_finance")} canRecordPayment={has("record_payment")} /> : null}
      {activeTab === "payments" && has("view_finance") ? <EventPayoutsSection key={`payouts:${makerspaceKey}`} makerspaceId={activeMakerspace.id} /> : null}
      {activeTab === "tobuy" ? (
        <ProcurementPanel
          key={makerspaceKey}
          makerspace={activeMakerspace}
          canChooseKind={canChooseToBuyKind}
          inventoryTabAvailable={allowedTabs.includes("inventory")}
        />
      ) : null}
      {activeTab === "consumables" && allowedTabs.includes("consumables") ? <ConsumablesPanel key={makerspaceKey} makerspace={activeMakerspace} canEditInventory={canEditInventory} /> : null}
      {activeTab === "repairs" && allowedTabs.includes("repairs") ? <RepairsPanel key={makerspaceKey} makerspace={activeMakerspace}
        actions={isSuperadmin ? [...actorActions, "manage_makerspace", "manage_machines", "edit_inventory", "manage_bookings"] : actorActions} /> : null}
      {activeTab === "incidents" && allowedTabs.includes("incidents") ? <IncidentRegister key={makerspaceKey} makerspace={activeMakerspace} /> : null}
      {activeTab === "schedule" && allowedTabs.includes("schedule") ? <SchedulePanel key={makerspaceKey} makerspace={activeMakerspace} allowedTabs={allowedTabs}
        guestOnly={guestOnly} singleTenantLocked={singleTenantLocked} groupByArea={canManageMakerspace} /> : null}
      {activeTab === "shop" && allowedTabs.includes("shop") ? <ShopPanel key={makerspaceKey} makerspace={activeMakerspace} actions={actorActions} isSuperadmin={isSuperadmin} /> : null}
      {activeTab === "donations" && allowedTabs.includes("donations") ? <DonationsArea key={makerspaceKey} makerspace={activeMakerspace} actions={actorActions} isSuperadmin={isSuperadmin} /> : null}
      {activeTab === "transfers" && (canEditInventory || isSuperadmin) ? (
        <StockTransferPanel
          key={makerspaceKey}
          makerspace={activeMakerspace}
          makerspaces={makerspaces}
          isSuperadmin={isSuperadmin}
          canEditInventory={canEditInventory}
        />
      ) : null}
      {activeTab === "stocktake" && canEditInventory ? <StocktakePanel key={makerspaceKey} makerspace={activeMakerspace} isSuperadmin={isSuperadmin} canConfigure={canManageMakerspace} /> : null}
      {activeTab === "containers" && canManageQr ? <ContainersPanel key={makerspaceKey} makerspace={activeMakerspace} canEditInventory={canEditInventory} /> : null}
      {activeTab === "ledger" ? (
        <Ledger
          key={makerspaceKey}
          makerspace={activeMakerspace}
          isSuperadmin={isSuperadmin}
          canExport={!getStaffAccess(actorActions, isSuperadmin, singleTenantLocked).handoutOnly}
        />
      ) : null}
      {activeTab === "warranty" && (canEditInventory || canSeePrinting) ? (
        <WarrantyPanel
          key={makerspaceKey}
          makerspace={activeMakerspace}
          canEditInventory={canEditInventory}
        />
      ) : null}
      {activeTab === "accountability" && allowedTabs.includes("accountability") ? (
        <AccountabilityPanel key={makerspaceKey} makerspace={activeMakerspace} isSuperadmin={isSuperadmin} inventoryView={!has("manage_members")} />
      ) : null}
      {activeTab === "reports" ? (
        <OperationsReports
          key={makerspaceKey}
          makerspace={activeMakerspace}
          makerspaces={makerspaces}
          isSuperadmin={isSuperadmin}
          printingOnly={printingOnly}
          canViewAudit={canViewAudit}
          canManageMachines={canManageMachines}
          canViewFinance={has("view_finance")}
        />
      ) : null}
      {activeTab === "direct" && (canIssueDirectLoan || has("return_request")) ? <DirectLoans key={makerspaceKey} makerspace={activeMakerspace} canIssueDirectLoan={canIssueDirectLoan} /> : null}
      {activeTab === "handover" && canCollectServiceRequests ? (
        <HandoverConsole key={makerspaceKey} makerspaceId={makerspaceKey} enabled />
      ) : null}
      {activeTab === "bulk" && canEditInventory ? <BulkImport key={makerspaceKey} makerspace={activeMakerspace} /> : null}
      {activeTab === "qr" && canManageQr ? <QrTools key={makerspaceKey} makerspace={activeMakerspace} /> : null}
      {activeTab === "scanner" && (canManageQr || has("view_inventory")) ? (
        <ScannerPanel
          key={makerspaceKey}
          makerspace={activeMakerspace}
          isSuperadmin={isSuperadmin}
          makerspaces={makerspaces}
        />
      ) : null}
      <StaffPlatformTabContent activeTab={activeTab} activeMakerspace={activeMakerspace} makerspaces={makerspaces} isSuperadmin={isSuperadmin} canManageMakerspace={canManageMakerspace} currentUser={currentUser} onAuthRefresh={onAuthRefresh} allowedTabs={allowedTabs} singleTenantLocked={singleTenantLocked} />
      {activeTab === "audit" && allowedTabs.includes("audit") ? <AuditLog makerspaceId={activeMakerspace?.id} actions={isSuperadmin ? undefined : actorActions} /> : null}
      <ModuleAnalytics key={`analytics:${makerspaceKey}:${activeTab}`} makerspace={activeMakerspace} tab={activeTab} singleTenantLocked={singleTenantLocked} guestOnly={guestOnly} />
      </Suspense></AllowedTabsContext.Provider>
    </StaffPanelErrorBoundary>
  );
}
