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
  flows: {
    "features/staff/platformConsole/KeyCopyReminder.tsx": {
      flow: "Confirm that the recovery keys were copied",
      states: {
        "confirmed": ["features/staff/platformConsole/KeyCopyReminder.test.tsx > names each file and goes away only after the operator confirms"],
        "save failed": ["features/staff/platformConsole/KeyCopyReminder.test.tsx > keeps the reminder and says why when saving fails"],
      },
    },
    "features/staff/platformConsole/MovedSpacesSection.tsx": {
      flow: "Recover a moved space",
      states: {
        "recover": ["features/staff/platformConsole/MovedSpacesSection.test.tsx > recovers an archived source with the target's abort receipt"],
        "load failed": ["features/staff/platformConsole/MovedSpacesSection.test.tsx > a failed load offers Retry instead of claiming nothing moved"],
      },
    }, ...part1Flows, ...part2Flows },
};
