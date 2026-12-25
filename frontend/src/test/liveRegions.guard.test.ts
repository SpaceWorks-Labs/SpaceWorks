// @vitest-environment node
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { conditionalStatusSites, countConditionalStatus, crossFileStatusSites, hiddenWhenEmptyLines, sourceModules } from "./liveRegionScan";

/**
 * Decision 2178: the line-web-02-r6 live-region guard over all of `src/`. `liveRegions.baseline.json` lists the
 * conditionally mounted `role="status"` sites that existed when the guard landed (fixed in the aud-a11y lane before 1.0,
 * result messages first). It may only shrink: a new site, or one more site in a listed file, fails; a fixed site fails
 * until its count is lowered or its file removed from the baseline. `features/events` has its own guard with reasons.
 *
 * line-web-02-r7 F1: "no new site can land" is a rule about the TOTAL, so the total is pinned here as a ratchet.
 * The JSON's counts must sum to exactly `BASELINE_SITES`. Raising the JSON therefore means raising this named
 * constant, in review, next to this comment; fixing a site means lowering both. A file split (the 300-line rule) may
 * move counts between entries in the JSON, as long as the total does not change.
 * r8 F1: recounted once with the AST scanner, the only raise this ratchet allows.
 * aud-a11y: all 506 sites fixed with `components/ui/LiveStatus` (the text goes to the always-mounted `LiveAnnouncer`
 * region: main.tsx for every route, Modal and DetailDrawer inside their own layer). The baseline is now empty: use
 * `LiveStatus` for a status message that mounts with its text.
 */
const BASELINE_SITES = 0;

/**
 * aud-a11y-r2 F4 widened the scanner (a computed role, an `aria-live`, an early `return null`, a component the same file
 * mounts conditionally); r3 F1 added any early `return` and the cross-file pass (a component another file mounts
 * conditionally). These sites match it but are right: each node exists before the text that matters, or its first text
 * is the screen that opens with it. Each has its reason; the list may only shrink. Not a baseline: never add a message
 * here. A message that appears WITH its node uses `LiveStatus` (r3 F1 fixed StaffPriceConfirmation, BulkIssueSummary,
 * ShopOrderPlaced, AccountDeletionReceipt and PricePreview that way; LockedOutBanner lost its role).
 */
const EMPTY = "The node mounts empty (or sr-only and empty) and a later result fills it, so the result is read.";
const PAGE = "Its first text is part of the screen that opens with it (a count, a step, a summary); each later change is read "
  + "because the node already exists.";
const LOADER = "A loading indicator named only by aria-label: nothing is spoken on mount, and the result that replaces it speaks.";
const REVIEWED: Record<string, { sites: number; why: string }> = {
  "components/BoxSpinner.tsx": { sites: 1, why: LOADER },
  "components/LogoLoader.tsx": { sites: 1, why: LOADER },
  "components/auth/TurnstileWidget.tsx": { sites: 1, why: EMPTY },
  "components/card-designer/AssetLibrary.tsx": { sites: 1, why: EMPTY },
  "components/card-designer/BrandPanel.tsx": { sites: 1, why: EMPTY },
  "components/card-designer/LogoMaker.tsx": { sites: 1, why: PAGE },
  "components/card-designer/NumberPatternFields.tsx": { sites: 1, why: PAGE },
  "components/card-designer/PreflightPanel.tsx": { sites: 1, why: PAGE },
  "components/delight/EasterEggs.tsx": { sites: 1, why: "Mounted with the maker-mode panel; its text changes only when the mode is toggled." },
  "components/delight/PatchWalkLoader.tsx": { sites: 1, why: LOADER },
  "components/ui/CameraCapture.tsx": { sites: 1, why: EMPTY },
  "features/auth/HostedIdpCallbackPage.tsx": { sites: 1, why: PAGE },
  "features/auth/KnownDevicesList.tsx": { sites: 1, why: EMPTY },
  "features/auth/MfaEmailCodeResend.tsx": { sites: 1, why: EMPTY },
  "features/auth/MfaFlow.tsx": { sites: 1, why: EMPTY },
  "features/auth/MfaRecoveryCodesStep.tsx": { sites: 1, why: EMPTY },
  "features/auth/PasswordStrength.tsx": { sites: 1, why: EMPTY },
  "features/auth/passkeys/PasskeyList.tsx": { sites: 1, why: EMPTY },
  "features/bookings/PublicBookingsPage.tsx": { sites: 1, why: PAGE },
  "features/community/staff/VolunteerQueue.tsx": { sites: 1, why: EMPTY },
  "features/discover/spaces/SpacesToolbar.tsx": { sites: 1, why: PAGE },
  "features/docs/DocsCode.tsx": { sites: 2, why: "The Copy button's own label, and a failure line that mounts empty and is filled when a copy fails." },
  "features/donations/GuestClaimNotice.tsx": { sites: 1, why: PAGE },
  "features/donations/GuestPaidClaim.tsx": { sites: 1, why: EMPTY },
  "features/finance/TaxSettings.tsx": { sites: 1, why: "A worked example that recalculates while the form is edited, debounced by 400 ms; its first appearance is the loaded form." },
  "features/forms/FileInput.tsx": { sites: 1, why: PAGE },
  "features/forms/FormBuilderV2.tsx": { sites: 1, why: EMPTY },
  "features/forms/QuizBuilder.tsx": { sites: 1, why: PAGE },
  "features/help/HelpIndex.tsx": { sites: 1, why: PAGE },
  "features/hosting/HostingRequestStatusPage.tsx": { sites: 1, why: PAGE },
  "features/inventory/PublicEventsPage.tsx": { sites: 1, why: PAGE },
  "features/inventory/PublicEvidenceUpload.tsx": { sites: 1, why: EMPTY },
  "features/landing/LandingHero.tsx": { sites: 1, why: PAGE },
  "features/landing/SpaceWorksDemo.tsx": { sites: 1, why: "Mounted with the demo; its text changes when the sample box is scanned." },
  "features/machine-jobs/MemberJobWatch.tsx": { sites: 1, why: EMPTY },
  "features/members/memberCard/CardPhotoUpload.tsx": { sites: 1, why: EMPTY },
  "features/members/wallet/CardPhotoSection.tsx": { sites: 1, why: EMPTY },
  "features/notifications/PersonalInbox.tsx": { sites: 1, why: "The unread count in the header; a change is read, its first value is the page." },
  "features/platformOverview/PlatformOverviewPage.tsx": { sites: 1, why: PAGE },
  "features/presence/PresenceNowBoard.tsx": { sites: 1, why: PAGE },
  "features/profile/username/UsernameField.tsx": { sites: 1, why: PAGE },
  "features/publicPages/PageSectionsEditor.tsx": { sites: 1, why: EMPTY },
  "features/publicPages/PageShare.tsx": { sites: 1, why: EMPTY },
  "features/shop/GuestIdentityFields.tsx": { sites: 1, why: EMPTY },
  "features/spaceDisplay/EventsCalendarSection.tsx": { sites: 1, why: "The month name, read when the month buttons change it." },
  "features/staff/BackupRestoreDialog.tsx": { sites: 1, why: PAGE },
  "features/staff/EventWebsiteLayout.tsx": { sites: 1, why: EMPTY },
  "features/staff/ImageUploader.tsx": { sites: 1, why: EMPTY },
  "features/staff/OfflineCheckInOperator.tsx": { sites: 1, why: "Queue counts mounted with the operator, changed by each offline scan." },
  "features/staff/OrganizationHoursBankEditor.tsx": { sites: 1, why: PAGE },
  "features/staff/PiiAccessBanner.tsx": { sites: 3, why: "Each banner stays mounted while grants open and close inside it; its first text is the page." },
  "features/staff/TenantMigrationUpload.tsx": { sites: 1, why: PAGE },
  "features/staff/areaOverview/AreaOverview.tsx": { sites: 1, why: "Counts that change with the area filter; the first counts are the page." },
  "features/staff/eventBadges/BadgeDesigner.tsx": { sites: 1, why: PAGE },
  "features/staff/eventCredentials/CertificateStudio.tsx": { sites: 1, why: PAGE },
  "features/staff/eventProgramme/BroadcastComposer.tsx": { sites: 1, why: PAGE },
  "features/staff/eventProgramme/CoverPhotoEditor.tsx": { sites: 1, why: EMPTY },
  "features/staff/eventProgramme/SeriesInvitesPanel.tsx": { sites: 1, why: PAGE },
  "features/staff/eventPublishing/PublishingQuestions.tsx": { sites: 1, why: PAGE },
  "features/staff/hackathonJudging/DefinitionEditor.tsx": { sites: 1, why: EMPTY },
  "features/staff/hackathonJudging/JudgingPanel.tsx": { sites: 1, why: PAGE },
  "features/staff/hackathonJudging/ResultsPanel.tsx": { sites: 1, why: PAGE },
  "features/staff/loanCharges/WaiveFeesDialog.tsx": { sites: 1, why: PAGE },
  "features/staff/membershipLifecycle/MemberRegisterList.tsx": { sites: 1, why: EMPTY },
  "features/staff/notificationDestinations/SigningSecretReveal.tsx": { sites: 1, why: EMPTY },
  "features/staff/panels/BulkImportResults.tsx": { sites: 1, why: PAGE },
  "features/staff/panels/DeviceEnrollmentModal.tsx": { sites: 1, why: EMPTY },
  "features/staff/panels/DeviceIdentitySection.tsx": { sites: 1, why: EMPTY },
  "features/staff/panels/EvidenceUpload.tsx": { sites: 1, why: EMPTY },
  "features/staff/panels/InventoryWorkspace.tsx": { sites: 1, why: EMPTY },
  "features/staff/panels/machine/adapters/AdapterWatch.tsx": { sites: 1, why: EMPTY },
  "features/staff/panels/machine/adapters/ShelfCalibrate.tsx": { sites: 1, why: PAGE },
  "features/staff/panels/machine/adapters/WatchViewer.tsx": { sites: 1, why: PAGE },
  "features/staff/panels/machine/typeWizard/MachineTypeWizard.tsx": { sites: 1, why: PAGE },
  "features/staff/panels/memberCards/ApprovalLevels.tsx": { sites: 1, why: EMPTY },
  "features/staff/panels/staffRoles/MachineScopePicker.tsx": { sites: 1, why: PAGE },
  "features/staff/panels/staffRoles/StaffBulkInviteDialog.tsx": { sites: 1, why: PAGE },
  "features/staff/panels/usersModals/CreateMakerspaceModal.tsx": { sites: 1, why: PAGE },
  "features/staff/platformParity/ProviderTestAction.tsx": { sites: 1, why: EMPTY },
  "features/staff/units/UnitEditDialog.tsx": { sites: 1, why: "The inherited instructions, shown while the field is empty and updated as the parent loads." },
};

it("adds no conditionally mounted status region outside the baseline", () => {
  const baseline = JSON.parse(readFileSync(join(process.cwd(), "src", "test", "liveRegions.baseline.json"), "utf8")) as Record<string, number>;
  const total = Object.values(baseline).reduce((sum, sites) => sum + sites, 0);
  expect(total, "the baseline total is a ratchet: lower BASELINE_SITES when you fix a site; never raise it").toBe(BASELINE_SITES);
  const found = conditionalStatusSites(join(process.cwd(), "src"), file => file.startsWith("features/events/"));
  const added = Object.entries(found).filter(([file, sites]) => sites > (baseline[file] ?? 0) + (REVIEWED[file]?.sites ?? 0));
  const stale = Object.entries(REVIEWED).filter(([file, row]) => (found[file] ?? 0) < row.sites).map(([file]) => file);
  expect(stale, "reviewed sites that are gone: lower or remove them in REVIEWED").toEqual([]);
  expect(added, "new conditionally mounted role=\"status\" sites: mount the node first, or drop the role").toEqual([]);
  const fixed = Object.entries(baseline).filter(([file, sites]) => (found[file] ?? 0) < sites);
  expect(fixed, "fixed sites still listed: lower or remove them in src/test/liveRegions.baseline.json").toEqual([]);
});

// r3 F1: a component whose root holds a raw status counts in its own file when ANOTHER file mounts it conditionally.
it("follows a status component into the file that mounts it", () => {
  const modules = {
    "Result.tsx": "export function Result() { return <p role=\"status\">Saved</p>; }",
    "Page.tsx": "export function Page({ done }) { return <div>{done ? <Result /> : null}</div>; }",
    "Shown.tsx": "export function Shown() { return <Result />; }",
  };
  expect(crossFileStatusSites(modules)).toEqual({ "Result.tsx": [{ name: "Result", line: 1, by: "Page.tsx" }] });
  expect(crossFileStatusSites({ "Result.tsx": modules["Result.tsx"], "Shown.tsx": modules["Shown.tsx"] })).toEqual({});
  const early = "export function Result({ data }) { if (!data) return <></>; return <p role=\"status\">{data}</p>; }";
  expect(countConditionalStatus(early)).toBe(1);
});

// aud-a11y-r4 F1: `empty:hidden` takes an empty region out of the accessibility tree; no reviewed list.
it("keeps every empty status region in the accessibility tree", () => {
  expect(hiddenWhenEmptyLines('const A = () => <p role="status" className="text-sm empty:hidden">{notice}</p>;')).toEqual([1]);
  expect(hiddenWhenEmptyLines('const A = () => <p aria-live="polite" className={`x ${tone} empty:hidden`}>{notice}</p>;')).toEqual([1]);
  expect(hiddenWhenEmptyLines('const A = () => <p role="status" className="text-sm empty:sr-only">{notice}</p>;')).toEqual([]);
  expect(hiddenWhenEmptyLines('const A = () => <p className="empty:hidden">{notice}</p>;')).toEqual([]);
  const found = Object.entries(sourceModules(join(process.cwd(), "src")))
    .flatMap(([file, source]) => hiddenWhenEmptyLines(source, file.endsWith(".tsx")).map(line => `${file}:${line}`));
  expect(found, "use empty:sr-only, not empty:hidden, on a status region").toEqual([]);
});
