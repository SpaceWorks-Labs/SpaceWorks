import type { AreaRegistry } from "./types";
import { flows as part1Flows } from "./platform/part1";
import { flows as part2Flows } from "./platform/part2";

/** UI-EDIT-B edit flows for platform (decisions 1121-1123). A pending entry is a known gap; map its states and drop the ceiling. */
export const registry: AreaRegistry = {
  area: "platform",
  owner: "UI-EDIT-B",
  owns: [
    "features/staff/platformConsole/",
    "features/staff/platformParity/",
    "features/staff/platformSpaceKeys/",
    "features/staff/platformSpaces/",
    "features/hosting/",
    "features/platformNotices/",
    "features/deployment/",
    "features/platformInsights/",
    "features/platformOverview/",
    "features/staff/ApiClientsPanel.tsx",
    "features/staff/ApiClientsTelegramSettings.tsx",
    "features/staff/BackupRestorePanel.tsx",
    "features/staff/DataExportsPanel.tsx",
    "features/staff/OAuthAppsSection.tsx",
    "features/staff/PlatformSocialAuthPanel.tsx",
    "features/staff/PlatformStripeConnectPanel.tsx",
    "features/staff/RecoveryQuarantinePanel.tsx",
    "features/staff/SecuritySettingsPanel.tsx",
    "features/staff/SelfHostMoveCard.tsx",
    "features/staff/SpaceBackupSection.tsx",
    "features/staff/SpacePacksPanel.tsx",
    "features/staff/SpaceRestoreFlow.tsx",
    "features/staff/TenantMigrationDisclosure.tsx",
    "features/staff/TenantMigrationExports.tsx",
    "features/staff/TenantMigrationIdentityDecisions.tsx",
    "features/staff/TenantMigrationImports.tsx",
    "features/staff/TenantMigrationPairings.tsx",
    "features/staff/TenantMigrationUpload.tsx",
  ],
  pendingCeiling: 0,
  flows: { ...part1Flows, ...part2Flows },
};
