import type { AreaRegistry } from "../types";

/** UI-EDIT-B edit flows for platform (decisions 1121-1123), part 2. */
export const flows: AreaRegistry["flows"] = {
    "features/staff/TenantMigrationIdentityDecisions.tsx": { flow: "Per-person identity decisions on import", states: {
      "submit decisions": ["features/staff/TenantMigrationPanel.test.tsx > submits an explicit resolution and membership disposition per person"],
      "link existing needs a target": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > awaiting identities: a link-existing choice without a target person keeps Submit disabled"],
      "refused": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a refused decision shows the server's sentence in an alert and keeps the choices"],
      "double submit": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a second click on Submit decisions while the first is in flight sends one request"],
    } },
    "features/staff/TenantMigrationImports.tsx": { flow: "Import, verify, run, activate or abort the target", states: {
      "pending inspection": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a job still being inspected says identity decisions come when it finishes"],
      "failed": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a failed job shows its reason in an alert"],
      "ready, run import": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a ready job keeps Run import disabled until the person confirms the review, and a refusal shows in an alert"],
      "double submit": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a second click on Run import while it is starting sends one request"],
      "importing": ["features/staff/TenantMigrationPanel.test.tsx > shows IMPORTING before cutover and ACTIVE only after activation"],
      "aborted": ["features/staff/TenantMigrationPanel.test.tsx > shows ABORTED distinctly and exposes the target abort receipt"],
      "active": ["features/staff/TenantMigrationPanel.test.tsx > uses persisted ACTIVE state after reload and hides one-way cutover actions"],
      "no pairing": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a completed job with no pairing says to link the servers first and offers no switch-over action"],
    } },
    "features/staff/TenantMigrationPairings.tsx": { flow: "Pin source and target deployment identities", states: {
      "none pinned": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > none pinned says so"],
      "pinned": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a pinned pairing lists its job and both fingerprints"],
      "submit": ["features/staff/TenantMigrationPanel.test.tsx > submits the prefilled target identity unchanged without age_recipient"],
      "not JSON": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > identities that are not JSON are refused in plain words and nothing is sent"],
      "refused": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a refused pairing shows the server's sentence in an alert and keeps the typed fields"],
      "double submit": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > a second click on Pin while the first is in flight sends one request"],
    } },
    "features/staff/TenantMigrationUpload.tsx": { flow: "Resume an interrupted encrypted archive upload", states: {
      "interrupted, wrong file": ["features/staff/__conditions__/PlatformMigration.conditions.test.tsx > an interrupted upload names how far it got and refuses a file of the wrong size"],
      "double submit": {"na":"The upload hook runs one chunk loop per job and the Resume button is replaced by the progress line while it runs (active = driving || isPending), so a second click cannot start a second loop."},
      "refused": {"na":"Chunk refusals are retried or reconciled in uploadArchive and shown through the shared migration ErrorText (role alert), which the import-state tests above already assert."},
    } },
    "features/staff/platformConsole/offsite/offsiteApi.ts": { flow: "Offsite backup destinations", states: {
      "save, edit, retire": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > saving a destination creates without an id and patches with one; retiring reloads the list"],
      "rehydrate": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > rehydrating posts the chosen destination and reloads nothing: it only copies bytes back"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformConsole/useCreateSpace.tsx": { flow: "Create a makerspace from the platform Spaces page", states: {
      "hosting off": ["features/staff/__conditions__/PlatformEmailAndSpaces.conditions.test.tsx > with hosting off there is no hosting choice and the space is created as own"],
      "hosting on": ["features/staff/__conditions__/PlatformEmailAndSpaces.conditions.test.tsx > with hosting on the choice defaults to own; picking hosted sets the type after creation"],
      "hosted step fails": ["features/staff/__conditions__/PlatformEmailAndSpaces.conditions.test.tsx > if the hosted step fails the space still exists as own and the toast says where to fix it"],
      "refused": ["features/staff/__conditions__/PlatformEmailAndSpaces.conditions.test.tsx > a refused create keeps the dialog open and shows the server's sentence in an alert"],
      "double submit": ["features/staff/__conditions__/PlatformEmailAndSpaces.conditions.test.tsx > a second click on Create while the first is in flight sends one request"],
    } },
    "features/staff/platformParity/accountsApi.ts": { flow: "Account action requests and cache refresh", states: {
      "restrict/suspend/restore paths": ["features/staff/platformParity/__conditions__/AccountsAccess.conditions.test.tsx > active person: suspend posts the suspended status", "features/staff/platformParity/__conditions__/AccountsAccess.conditions.test.tsx > restricted person: offers Restore access only"],
      "cache refresh after a change": ["features/staff/platformParity/__conditions__/AccountsAccess.conditions.test.tsx > active person without staff roles: restrict needs a reason, posts once and refreshes both lists"],
    } },
    "features/staff/platformParity/chatTemplatesApi.ts": { flow: "Chat templates (platform and space surfaces)", states: {
      "platform vs space route": ["features/staff/platformParity/__conditions__/PlatformParityHooks.conditions.test.tsx > the platform surface writes under the platform route with the platform session, a space manager under their own space"],
      "delete reloads the surface list": ["features/staff/platformParity/__conditions__/PlatformParityHooks.conditions.test.tsx > deleting a template reloads the list for that surface only"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformParity/ipAccessApi.ts": { flow: "IP rules and blocks", states: {
      "create, delete, unblock": ["features/staff/platformParity/__conditions__/PlatformParityHooks.conditions.test.tsx > creating and deleting a rule reload the rules; unblocking reloads the blocks"],
      "self-lockout refusal": ["features/staff/platformParity/__conditions__/PlatformParityHooks.conditions.test.tsx > a refused rule (a range that would lock the operator out) keeps its sentence and reloads nothing"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformParity/nativeAppsApi.ts": { flow: "Native apps: register, change, revoke", states: {
      "register, change, revoke": ["features/staff/platformParity/__conditions__/PlatformParityHooks.conditions.test.tsx > registering posts, changing patches, and revoking is a status change on the same route"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformParity/providersApi.ts": { flow: "Provider settings (sms, push, whatsapp, attestation, login methods)", states: {
      "save replaces cache": ["features/staff/platformParity/__conditions__/PlatformHooks2.conditions.test.tsx > saving a provider sends secrets only in this body and replaces the cached settings"],
      "login methods and test": ["features/staff/platformParity/__conditions__/PlatformHooks2.conditions.test.tsx > login methods use their own route, and a test send is a separate POST that reloads nothing"],
      "refusal": ["features/staff/platformParity/__conditions__/PlatformHooks2.conditions.test.tsx > a refused provider save keeps its sentence and the cache is untouched"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling dialog's button (ActionDialog disables on pending)."},
    } },
    "features/staff/platformParity/requestsApi.ts": { flow: "Platform request queues: archive, API key, subdomain decisions", states: {
      "archive approval reloads health and space lists": ["features/staff/platformParity/__conditions__/PlatformParityHooks.conditions.test.tsx > approving an archive reloads the queue, the Spaces health cards and the space lists"],
      "API key approval keeps the secret out of lists": ["features/staff/platformParity/__conditions__/PlatformParityHooks.conditions.test.tsx > approving an API key request reloads only its queue: the secret stays in the mutation, not a list"],
      "already decided": ["features/staff/platformParity/__conditions__/PlatformParityHooks.conditions.test.tsx > a decision that was already made keeps its sentence and reloads nothing"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformParity/restoreDrillsApi.ts": { flow: "Restore drills", states: {
      "settings and run": ["features/staff/platformParity/__conditions__/PlatformHooks2.conditions.test.tsx > saving drill settings reloads them; running a drill queues it and reloads the reports"],
      "no backup to drill": ["features/staff/platformParity/__conditions__/PlatformHooks2.conditions.test.tsx > a drill for a space with no restorable backup keeps its sentence and reloads nothing"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling dialog's button (ActionDialog disables on pending)."},
    } },
    "features/staff/platformParity/selfhostMovesApi.ts": { flow: "Operator approves, declines, exports or deletes the file of a self-host move", states: {
      "approve with note, reload list": ["features/staff/platformParity/__conditions__/SelfhostMoves.conditions.test.tsx > approve: sends the note, closes and reloads the move list"],
      "decline copy": ["features/staff/platformParity/__conditions__/SelfhostMoves.conditions.test.tsx > decline: names the space and says it stays on the platform"],
      "export needs a valid key": ["features/staff/platformParity/__conditions__/SelfhostMoves.conditions.test.tsx > export: needs a valid age key, and says what is wrong with an invalid one","features/staff/platformParity/__conditions__/SelfhostMoves.conditions.test.tsx > export: a valid key is sent as the recipient"],
      "delete file is a danger confirm": ["features/staff/platformParity/__conditions__/SelfhostMoves.conditions.test.tsx > delete file: a danger confirm that says the download ends"],
      "refusal stays in the dialog": ["features/staff/platformParity/__conditions__/SelfhostMoves.conditions.test.tsx > a refusal stays in the dialog and the dialog does not close"],
      "double submit": ["features/staff/platformParity/__conditions__/SelfhostMoves.conditions.test.tsx > sends the decision once while the request is in flight"],
    } },
    "features/staff/platformParity/ssoApi.ts": { flow: "Sign-in providers: create and update", states: {
      "create and update, refusal": ["features/staff/platformParity/__conditions__/PlatformParityHooks.conditions.test.tsx > creating and updating a sign-in provider reload the provider list; a refusal keeps its sentence"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformSpaceKeys/spaceKeysApi.ts": { flow: "Space key rotation, archive key jobs and capability purge", states: {
      "rotate with typed slug": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > rotating a key sends the typed slug and puts the answer straight into the cache without a reload"],
      "wrong slug refused": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > a wrong typed slug keeps its sentence so nothing is rotated by mistake"],
      "archive job and purge reload": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > archive re-encrypt or purge reloads the keys; a capability purge reloads its plans"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformSpaces/BulkPlanAssign.tsx": { flow: "Give several hosted spaces the same plan", states: {
      "own spaces not offered": ["features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > own (self-run) spaces are not offered, and a page with no hosted space shows nothing","features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > lists only hosted spaces and only active plans"],
      "needs space and plan; trial validated": ["features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > assign needs a space and a plan, and a negative trial blocks it"],
      "assign reloads lists": ["features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > assigning reloads the health list, the plan lists and the plan counts"],
      "all-or-nothing refusal names the space": ["features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > an all-or-nothing refusal names the space that blocked it and the cause"],
      "double submit": ["features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > sends one assignment while the first is in flight"],
    } },
    "features/staff/platformSpaces/SubdomainProvisionSection.tsx": { flow: "Give a space a platform subdomain", states: {
      "not platform-hosted or not servable (404): not offered": ["features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > a space that is not platform-hosted offers no subdomain form","features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > a suspended or archived space (404) offers nothing"],
      "custom domain set: replacement warned": ["features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > a custom domain is warned about before it is replaced"],
      "provision and reload": ["features/staff/platformSpaces/SubdomainProvisionSection.test.tsx > provisions a platform subdomain for the space","features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > success reloads the health list and clears the label"],
      "label refusal on the field": ["features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > a taken label is shown on the label field, not in a general alert, and the typed label stays"],
      "double submit": ["features/staff/platformSpaces/__conditions__/SpaceWebAndPlans.conditions.test.tsx > provisions once while the request is in flight, even if the form is submitted again"],
    } },
    "features/staff/platformSpaces/announcementsApi.ts": { flow: "Platform announcements", states: {
      "create and cancel reload banners": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > creating or cancelling an announcement reloads the list and the live banners every console reads"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformSpaces/limitDefaultsApi.ts": { flow: "Platform limit defaults", states: {
      "save reloads limits and health": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > saving platform limit defaults puts the changed keys and reloads the space limits and health cards"],
      "refusal": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > a refused default keeps its sentence and reloads nothing"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformSpaces/limitsApi.ts": { flow: "Space limit overrides, bulk overrides, hosting switch and type, request rates", states: {
      "single and bulk overrides": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > space overrides put under the space; bulk overrides post once for up to 50 spaces and reload limits and health"],
      "bulk all-or-nothing refusal": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > an all-or-nothing bulk refusal keeps the failed space id so the screen can name it"],
      "hosting switch": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > the hosting switch sends a boolean as enabled or an object as is, and reloads the public config"],
      "request rate set and clear": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > a request rate is set with PUT and cleared with DELETE"],
      "hosting type": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > changing a space's hosting type reloads its limits and the health cards"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformSpaces/onboardingApi.ts": { flow: "Hosting request decisions", states: {
      "approve creates a space, reject does not": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > approving a hosting request also reloads the Spaces health cards (it creates a space); rejecting does not"],
      "already decided": ["features/staff/platformSpaces/__conditions__/PlatformSpacesHooks.conditions.test.tsx > a request that was already decided keeps its sentence and reloads nothing"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling screen's button, which disables on isPending (see the dialog tests in this lane)."},
    } },
    "features/staff/platformSpaces/plansApi.ts": { flow: "Edit a hosting plan with a dry-run confirm before limits are lowered", states: {
      "edit lowers a limit or feature: dry run first, who would be over": ["features/staff/platformSpaces/__conditions__/PlanDryRun.conditions.test.tsx > lowering a limit sends the dry run first and shows who would be over, saving nothing yet"],
      "confirm saves, post-save list is the fallback": ["features/staff/platformSpaces/__conditions__/PlanDryRun.conditions.test.tsx > confirming then sends the real save, and the post-save list is the fallback","features/staff/platformSpaces/__conditions__/PlanOverLimit.conditions.test.tsx > warns before saving that nothing is deleted, then lists the spaces over the new limit and waits for Done"],
      "back to editing, nobody over, nothing lowered": ["features/staff/platformSpaces/__conditions__/PlanDryRun.conditions.test.tsx > Back to editing keeps the typed value and never sends the real save","features/staff/platformSpaces/__conditions__/PlanDryRun.conditions.test.tsx > a dry run with nobody over saves straight away","features/staff/platformSpaces/__conditions__/PlanDryRun.conditions.test.tsx > an edit that lowers nothing skips the dry run"],
      "refusal": ["features/staff/platformSpaces/__conditions__/PlanDryRun.conditions.test.tsx > a refused dry run shows the sentence in the form and sends no save"],
      "double submit": ["features/staff/platformSpaces/__conditions__/PlanDryRun.conditions.test.tsx > sends the dry run once while it is in flight"],
    } },
    "features/staff/platformSpaces/spacesApi.ts": { flow: "Space lifecycle controls (suspend, archive, purge, read-only, schedule, transfer)", states: {
      "success reloads health": ["features/staff/platformParity/__conditions__/PlatformHooks2.conditions.test.tsx > success reloads the health cards and tells the caller"],
      "purge refused for unsettled money": ["features/staff/platformParity/__conditions__/PlatformHooks2.conditions.test.tsx > a purge refused for unsettled money keeps its code, its sentence and the amounts, and reloads nothing","features/staff/platformSpaces/__conditions__/PurgeRefusal.conditions.test.tsx > keeps the dialog open, says nothing was deleted and lists the amounts when the body carries them"],
      "archive blocked by live bookings": ["features/staff/platformParity/__conditions__/PlatformHooks2.conditions.test.tsx > an archive refused because the space has live bookings keeps its sentence and reloads nothing"],
      "double submit": {"na":"Hook file: the in-flight guard is the calling dialog's button (ActionDialog disables on pending)."},
    } },
};
