import { ph, t } from "@lingui/core/macro";
import { useUnitLimited } from "./units/unitLimit";
import { featureEnabled } from "../../lib/features";
import { consoleSessionHref } from "../../lib/api/sessionContext";
import { Link, Navigate, useLocation } from "react-router-dom";
import type { ReactNode } from "react";

import { StaffShell } from "./StaffShell";
import { Callout, PageHeader } from "../../components/ui";
import { StaffListContext } from "./StaffListContext";
import { SetupChecklist } from "./SetupChecklist";
import { StaffTabContent } from "./StaffTabContent";
import { PiiAccessBanner } from "./PiiAccessBanner";
import { StaffScreenHelp } from "../help/HelpLink";
import { StaffHelpContext } from "../help/staffHelpContext";
import { EmptyState } from "../../components/ui/EmptyState";
import { getStaffAccess, STAFF_TAB_KEYS, TAB_LABELS, staffLandingTab } from "./staffAccess";
import {
  filterTabsByEnabledModules,
  readStoredStaffTab,
  keptStaffSubPath,
  staffMakerspaceSlugFromPath,
  staffSubPathFromPath,
  staffTabPath,
  SUPERADMIN_GLOBAL_TABS,
  tabFromStaffPath,
} from "./staffTabs";
import { useAssignedRepairsTab } from "./repairs/useAssignedRepairsTab";
import { isOrganizationDerived, MEMBERSHIP_ONLY_TABS, spaceRoleLabel, tabCarriesSpace, tabsForSpaceAuthority, withSpaceHint, workLandingTab } from "./spaceAuthority";
import type { StaffAuthUser } from "../../lib/api";
import { leaveThen } from "../../lib/unsavedWork";
import type { Makerspace } from "./panels/shared";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function StaffWorkspace({
  activeMakerspace,
  actions,
  isMachineOnly,
  canConfigureMachineTypes,
  guestOnly,
  isSuperadmin,
  makerspaces,
  onAuthRefresh,
  selected,
  setSelected,
  setTab,
  signOut,
  singleTenantLocked,
  lockedMakerspaceId,
  user,
  notice,
}: {
  activeMakerspace?: Makerspace;
  actions: readonly string[];
  isMachineOnly: boolean;
  canConfigureMachineTypes: boolean;
  guestOnly: boolean;
  isSuperadmin: boolean;
  makerspaces: Makerspace[];
  onAuthRefresh: () => void;
  selected: number | null;
  setSelected: (id: number | null) => void;
  setTab: (tab: string) => void;
  signOut: () => Promise<void>;
  singleTenantLocked: boolean;
  lockedMakerspaceId?: number;
  user: StaffAuthUser;
  /** A console-wide notice above the page, e.g. the staff two-step grace banner (#128 C-1). */
  notice?: ReactNode;
}) {
  const location = useLocation();
  const {
    allowedTabs,
    canChooseToBuyKind,
    canEditInventory,
    canIssueDirectLoan,
    canCollectServiceRequests,
    canManageMakerspace,
    canUseMemberCards,
    canManageEvents,
    canManageBookings,
    canManageMachines,
    canManageQr,
    canSeeHardware,
    canSeePrinting,
    canUseToBuy,
    canViewAudit,
    defaultTab,
    grantOnly,
    handoutOnly,
    printingOnly,
  } = getStaffAccess(actions, isSuperadmin, singleTenantLocked, isMachineOnly, Boolean(user.event_grants?.length), Boolean(user.booking_grants?.length),
    user.has_organizations !== false);
  const visibleMakerspaces =
    singleTenantLocked && activeMakerspace
      ? [activeMakerspace]
      : makerspaces;
  const activeMembership = user.makerspaces.find((item) => item.id === selected);
  // UI-TENANCY P1-1: an organization-derived entry never sees the membership-only pages the server refuses it.
  const orgDerived = !isSuperadmin && isOrganizationDerived(activeMembership);
  // Delivery logs are whole-space (2251): staff limited to a unit are not offered them.
  // The space row says so where it can; the unit list is the fallback and only exists with units on.
  const unitListAsked = useUnitLimited(activeMakerspace?.id ?? 0, canManageMakerspace && !isSuperadmin
    && featureEnabled(activeMakerspace?.enabled_features ?? [], "membership.units"));
  const unitLimited = !isSuperadmin && (activeMakerspace?.staff_limited ?? unitListAsked);
  const routeTab = tabFromStaffPath(location.pathname, guestOnly);
  const areaTabs = filterTabsByEnabledModules(allowedTabs, activeMakerspace, isSuperadmin ? undefined : actions, isSuperadmin);
  const switchedTabs = useAssignedRepairsTab(activeMakerspace, allowedTabs, areaTabs, (routeTab || readStoredStaffTab()) === "repairs");
  const moduleAllowedTabs = tabsForSpaceAuthority(switchedTabs, isSuperadmin ? undefined : activeMembership)
    .filter((tab) => !(unitLimited && tab === "email-logs"));
  const routeTabDenied =
    !!routeTab && STAFF_TAB_KEYS.includes(routeTab) && !moduleAllowedTabs.includes(routeTab);
  const requestedTab = routeTab || readStoredStaffTab();
  const activeTab = moduleAllowedTabs.includes(requestedTab)
    ? requestedTab
    : moduleAllowedTabs.includes(defaultTab)
      ? defaultTab
      // Decision 217: a module-hidden home falls back by the same per-role landing order.
      : (orgDerived ? workLandingTab(moduleAllowedTabs) : undefined) ?? staffLandingTab(moduleAllowedTabs) ?? defaultTab;
  // Without this the redirect below strips `/admin/machines/12-laser` back to
  // `/admin/machines` on every load, because the two strings differ -- so a per-type deep
  // link could never survive its first render. The rule lives in `keptStaffSubPath` so it
  // is testable on its own; rendering this whole workspace to assert one path string is
  // how that regression stays uncaught.
  const keptSubPath = keptStaffSubPath(
    routeTab,
    activeTab,
    staffSubPathFromPath(location.pathname, guestOnly),
  );
  const activeTabPath = activeTab
    ? staffTabPath(activeTab, guestOnly, isSuperadmin ? undefined : activeMakerspace?.slug, singleTenantLocked, keptSubPath)
    : staffTabPath(defaultTab, guestOnly, isSuperadmin ? undefined : activeMakerspace?.slug, singleTenantLocked);
  // Super Admin is GLOBAL authority and must win over any local membership row: a superuser who
  // also holds a membership would otherwise be announced as "Member". The deleted sidebar
  // prioritised it the same way.
  const activeRoleName = isSuperadmin ? t`Super Admin` : spaceRoleLabel(activeMembership);
  // UI-TENANCY P2-2: a space switch keeps the tab (useConsoleSession), but a tab the new space
  // does not allow lands on the role's home; only a typed or bookmarked URL shows the denial.
  const routeState = location.state as { spaceSwitch?: boolean; unavailableTab?: string; otherSpace?: boolean } | null;
  const spaceSwitch = Boolean(routeState?.spaceSwitch);

  // A stale hardware bookmark for a machine-only actor returns to their allowed tab.
  const normalizedDeniedTabs = new Set(["requests"]);
  const normalizeDenied = routeTabDenied && !!routeTab && (
    normalizedDeniedTabs.has(routeTab) || spaceSwitch || (isSuperadmin && routeTab === "dashboard")
    || (orgDerived && MEMBERSHIP_ONLY_TABS.includes(routeTab))
  );
  // P2-4: the platform pages are not this space's, so the "working in" warning stays off them.
  const platformPage = SUPERADMIN_GLOBAL_TABS.includes(activeTab) || activeTab === "organizations";
  const spaceName = activeMakerspace?.name ?? "";
  // UX rule empty-nav-state / back-stack-integrity: a page that is not open here is explained, not silently swapped.
  const explainRedirect = routeTabDenied && (spaceSwitch || (orgDerived && MEMBERSHIP_ONLY_TABS.includes(routeTab)));
  // P3-2: the superadmin's URL has no slug, so it names the chosen space in `for_space` instead.
  const hintSlug = isSuperadmin && !singleTenantLocked && activeMakerspace && tabCarriesSpace(activeTab, SUPERADMIN_GLOBAL_TABS)
    ? activeMakerspace.slug : "";
  const search = hintSlug ? withSpaceHint(location.search || "?", hintSlug).replace(/^\/[^?#]*/, "") : location.search;
  // P3-3: a person's link to a space they do not staff opens their selected space; say so, without
  // naming or confirming the other space (the server lists only the spaces this account may open).
  const routeSlug = staffMakerspaceSlugFromPath(location.pathname, guestOnly);
  const otherSpace = !isSuperadmin && !singleTenantLocked && !!activeMakerspace && !!routeSlug && routeSlug !== activeMakerspace.slug;
  if ((!routeTabDenied || normalizeDenied) && (location.pathname !== activeTabPath || search !== location.search)) {
    // Hashes are dropped (W15), except that a pre-split `/admin/settings#section` bookmark
    // keeps its anchor so the Settings panel can open the subpage that now holds it.
    const hash = routeTab === "settings" && activeTab === "settings" ? location.hash : "";
    const state = explainRedirect || otherSpace ? { ...(explainRedirect ? { unavailableTab: routeTab } : {}), ...(otherSpace ? { otherSpace: true } : {}) } : undefined;
    return <Navigate replace to={activeTabPath + search + hash} state={state} />;
  }
  const unavailablePage = routeState?.unavailableTab ? TAB_LABELS[routeState.unavailableTab] ?? routeState.unavailableTab : "";
  const herePage = TAB_LABELS[activeTab] ?? activeTab;
  // Another space replaces the page, so typed text is asked about before the choice changes anything (leave-guard-r2 F1).
  // A page that is not about one space stays on screen and needs no question.
  const chooseSpace = (id: number | null) => {
    if (id !== null && !guestOnly && !tabCarriesSpace(activeTab, SUPERADMIN_GLOBAL_TABS)) setSelected(id);
    else leaveThen(() => setSelected(id));
  };

  return (
    <StaffListContext.Provider value={{ ownerName: user.username, actorId: user.id, canShare: canManageMakerspace, actions, isSuperadmin, orgDerived, makerspace: activeMakerspace }}>
    <StaffHelpContext.Provider value={{ makerspace: activeMakerspace, singleTenant: singleTenantLocked, platform: isSuperadmin }}>
      <StaffShell activeMakerspace={activeMakerspace} allowedTabs={moduleAllowedTabs} activeTab={routeTabDenied ? "" : activeTab}
        guestOnly={guestOnly} singleTenantLocked={singleTenantLocked} handoutOnly={handoutOnly} grantOnly={grantOnly} user={user}
        roleName={activeRoleName} isSuperadmin={isSuperadmin} makerspaces={makerspaces} setSelected={chooseSpace}
        setTab={setTab} signOut={signOut} actions={actions}>
        {notice}
        {routeState?.otherSpace && !routeTabDenied ? <LiveStatus as="div" className="mb-4"><Callout size="inline" tone="warn"
          lead={t`You don't have access to that space; showing ${spaceName}.`} /></LiveStatus> : null}
        {unavailablePage && !routeTabDenied ? <LiveStatus as="div" className="mb-4"><Callout size="inline" tone="warn"
          lead={t`${unavailablePage} isn't open to you in ${spaceName}.`}
          body={orgDerived && MEMBERSHIP_ONLY_TABS.includes(routeState?.unavailableTab ?? "") ? t`Your access here comes through an organization, and that page is for the space's own staff. You're on ${herePage} instead.` : t`You're on ${herePage} instead.`} /></LiveStatus> : null}
        {/* #115: say plainly whose space this is; Lane C's PII banner is the action that opens or
            closes the window (the Users tab already renders it, so it is not shown twice there). */}
        {isSuperadmin && activeMakerspace && actions.length > 0 && !platformPage ? <div className="mb-4 grid gap-3"><Callout size="inline" tone="warn"
          lead={t`Working in ${spaceName} as the platform superadmin.`}
          body={t`Every change is audited in this space.`} />
          {activeTab !== "users" ? <PiiAccessBanner key={`pii:${activeMakerspace.id}`} makerspaceId={activeMakerspace.id} compact /> : null}</div> : null}
        {routeTabDenied ? <PageHeader title={t`Page unavailable`} /> : null}
        {routeTabDenied ? null : <StaffScreenHelp tab={activeTab} makerspace={activeMakerspace} singleTenant={singleTenantLocked} platform={isSuperadmin} />}
          {routeTabDenied ? (
            <EmptyState
              title={t`Access denied`}
              description={t`You don't have permission to view this page, or it isn't enabled for this makerspace.`}
              action={
                <Link className="desk-button-primary" to={consoleSessionHref(activeTabPath)}>
                  {TAB_LABELS[activeTab] ? t`Go to ${ph({ tabLabel: TAB_LABELS[activeTab] })}` : t`Go to your workspace`}
                </Link>
              }
            />
          ) : (
            <StaffTabContent
              assignedRepairs={switchedTabs !== areaTabs}
              activeMakerspace={activeMakerspace}
              activeTab={activeTab}
              progress={activeMakerspace && canManageMakerspace && activeTab === "dashboard" ? <SetupChecklist key={`${user.username}:${activeMakerspace.id}`} makerspace={activeMakerspace} owner={user.username} allowedTabs={moduleAllowedTabs} guestOnly={guestOnly} singleTenantLocked={singleTenantLocked} /> : undefined}
              guestOnly={guestOnly || handoutOnly}
              makerspaces={visibleMakerspaces}
              isSuperadmin={isSuperadmin}
              currentUser={user}
              onAuthRefresh={onAuthRefresh}
              printingOnly={printingOnly}
              canChooseToBuyKind={canChooseToBuyKind}
              canEditInventory={canEditInventory}
              canIssueDirectLoan={canIssueDirectLoan}
              canCollectServiceRequests={canCollectServiceRequests}
              canUseToBuy={canUseToBuy}
              canManageQr={canManageQr}
              canManageMakerspace={canManageMakerspace}
              canUseMemberCards={canUseMemberCards}
              canManageEvents={canManageEvents}
              canManageBookings={canManageBookings}
              canManageMachines={canManageMachines}
              isMachineOnly={isMachineOnly}
              canConfigureMachineTypes={canConfigureMachineTypes}
              canSeeHardware={canSeeHardware}
              canSeePrinting={canSeePrinting}
              canViewAudit={canViewAudit}
              singleTenantLocked={singleTenantLocked}
              lockedMakerspaceId={lockedMakerspaceId}
            />
          )}
      </StaffShell>
    </StaffHelpContext.Provider>
    </StaffListContext.Provider>
  );
}
