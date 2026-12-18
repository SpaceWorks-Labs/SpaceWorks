import { t } from "@lingui/core/macro";
import { Suspense, type ReactNode } from "react";
import { LogoLoader } from "../../components/LogoLoader";
import { ListLayout } from "../../components/layouts";
import type { StaffAuthUser } from "../../lib/api";
import type { Makerspace } from "./panels/shared";
import { StaffPanelErrorBoundary } from "./StaffPanelErrorBoundary";
import { PlatformProgrammeDashboard } from "./eventProgramme/PlatformProgrammeDashboard";
import { PLATFORM_CONSOLE_PAGES, PlatformConsoleContent } from "./platformConsole/platformConsolePages";
import { GrantedResourcesPanel } from "./GrantedResourcesPanel";
import { OrganizationAnalyticsPanel, OrganizationsPanel, OrganizedEventsPanel, PlatformSpacesPanel } from "./StaffTabLoaders";

type Props = {
  activeTab: string; activeMakerspace?: Makerspace; makerspaces: Makerspace[]; isSuperadmin: boolean;
  currentUser: StaffAuthUser; onAuthRefresh: () => void; singleTenantLocked: boolean; lockedMakerspaceId?: number;
};

function panel(resetKey: string, body: ReactNode) {
  return <StaffPanelErrorBoundary resetKey={resetKey}><Suspense fallback={<LogoLoader label={t`Loading panel`} />}>{body}</Suspense></StaffPanelErrorBoundary>;
}

/**
 * The pages that need no chosen space (platform consoles, organizations, assigned resources, the cross-venue
 * organizer pages) and the "No makerspace" message. Returns null when the tab is a space page and a space is
 * chosen, so `StaffTabContent` renders it. Split out of StaffTabContent.tsx to keep it under the file ceiling.
 */
export function spacelessTabContent({ activeTab, activeMakerspace, makerspaces, isSuperadmin, currentUser, onAuthRefresh,
  singleTenantLocked, lockedMakerspaceId }: Props): ReactNode | null {
  if (activeTab === "platform-dashboard" && isSuperadmin && !singleTenantLocked) return panel("platform-dashboard", <PlatformProgrammeDashboard />);
  if (activeTab === "platform-spaces" && isSuperadmin && !singleTenantLocked) return panel("platform-spaces", <PlatformSpacesPanel />);
  // The other platform pages (People & access, Security, Data & recovery, Settings, Analytics) need no chosen space.
  if (PLATFORM_CONSOLE_PAGES.includes(activeTab) && isSuperadmin && !singleTenantLocked) {
    return panel(activeTab, <PlatformConsoleContent activeTab={activeTab} activeMakerspace={activeMakerspace} makerspaces={makerspaces} currentUser={currentUser} onAuthRefresh={onAuthRefresh} />);
  }
  if (activeTab === "organizations") return panel("organizations", <OrganizationsPanel isSuperadmin={isSuperadmin} makerspaces={makerspaces} />);
  if (activeTab === "granted" && (currentUser.event_grants?.length || currentUser.booking_grants?.length)) {
    if (singleTenantLocked && lockedMakerspaceId === undefined) return <ListLayout header={{ title: t`Assigned resources` }} state={{ status: "ready" }}
      isEmpty empty={{ message: t`Unable to resolve this makerspace.` }} body={{ kind: "rows", rows: null }} />;
    return panel("granted", <GrantedResourcesPanel eventGrants={currentUser.event_grants} bookingGrants={Boolean(currentUser.booking_grants?.length)} bookingGrantList={currentUser.booking_grants} makerspaceId={singleTenantLocked ? lockedMakerspaceId : undefined} />);
  }
  // Cross-venue organizer pages read no space: an organization member without a space role opens them too.
  if (!activeMakerspace && activeTab === "organized" && !isSuperadmin) return panel("organized", <OrganizedEventsPanel />);
  if (!activeMakerspace && activeTab === "organization-analytics" && !isSuperadmin && !singleTenantLocked) {
    return panel("organization-analytics", <OrganizationAnalyticsPanel makerspaces={makerspaces} />);
  }
  if (!activeMakerspace) {
    return <ListLayout header={{ title: t`No makerspace` }} state={{ status: "ready" }}
      isEmpty empty={{ message: t`Assign a makerspace to this account.` }} body={{ kind: "rows", rows: null }} />;
  }
  return null;
}
