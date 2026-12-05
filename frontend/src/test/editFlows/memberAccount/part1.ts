import type { EditFlow, TestRef } from "../types";

const test = (path: string) => (title: string): TestRef => `features/members/${path}.test.tsx > ${title}`;
const memberAccountDeletionExisting = test("MemberAccountDeletion");
const accountDeletionTest = test("__conditions__/AccountDeletion.conditions");
const accountLinkFlowExisting = test("accountLink/AccountLinkFlow");
const accountLinkPasskeyExisting = test("accountLink/AccountLinkPasskey");
const accountLinkFlowTest = test("accountLink/__conditions__/AccountLinkFlow.conditions");
const oAuthConsentPageTest = test("apiAccess/__conditions__/OAuthConsentPage.conditions");
const personalApiAccessPageTest = test("apiAccess/__conditions__/PersonalApiAccessPage.conditions");
const personalApiAccessPageExisting = test("apiAccess/PersonalApiAccessPage");
const memberCalendarLinksExisting = test("calendarFeeds/MemberCalendarLinks");
const calendarFeedLinkTest = test("calendarFeeds/__conditions__/CalendarFeedLink.conditions");
const certificateApiTest = test("certificates/__conditions__/certificateApi.conditions");
const memberAccountExisting = test("MemberAccount");
const memberAccountExportsTest = test("__conditions__/MemberAccountExports.conditions");
const memberAccountLifecycleExisting = test("MemberAccountLifecycle.states");
const memberAccountLifecycleTest = test("__conditions__/MemberAccountLifecycle.conditions");

export const flows: Readonly<Record<string, EditFlow>> = {
  "features/members/accountDeletionApi.ts": {
    flow: "Confirm account deletion and clear the signed-in identity and private cache.",
    states: {
      deletes: [memberAccountDeletionExisting("requires exact typed confirmation, then clears identity and private caches")],
      cannotRestore: [memberAccountDeletionExisting("discloses non-restorable provider accounts before confirmation")],
      blockers: [memberAccountDeletionExisting("links blockers to their owning makerspace and hides confirmation")],
      newBlocker: [memberAccountDeletionExisting("handles a server-side race by showing refreshed blockers")],
      reauthenticationRequired: [memberAccountDeletionExisting("requires password reauthentication before deletion")],
      pendingSubmit: [accountDeletionTest("sends deletion once when its confirmation is pending")],
      previewOutage: [memberAccountDeletionExisting("shows a retry for preview failures")],
      moduleOff: { na: "Account deletion is global and does not require tenant membership or self-service." },
      version: { na: "Deletion rechecks obligations in its transaction and accepts only the confirmation word." },
    },
  },
  "features/members/AccountDeletionReauthentication.tsx": {
    flow: "Verify a fresh password, phone code or linked provider before deleting the account.",
    states: {
      password: [memberAccountDeletionExisting("requires password reauthentication before deletion")],
      phone: [memberAccountDeletionExisting("verifies a phone-only account with a bound code")],
      providerFactor: [memberAccountDeletionExisting("finishes a provider's emailed second factor in the same intent")],
      noMethod: [memberAccountDeletionExisting("shows the contact fallback when no reauthentication method is usable")],
      bindingAndPending: [accountDeletionTest("does not resubmit an identity check while pending and invalidates both checks")],
      invalidProof: [accountDeletionTest("shows failed identity proof without allowing a retry shortcut")],
      unavailable: [accountDeletionTest("offers Retry if the identity provider is unavailable")],
      destructive: { na: "A fresh proof only unlocks the separately confirmed account deletion form." },
      version: { na: "Reauthentication uses session-bound proof and does not accept an expected version." },
    },
  },
  "features/members/accountLink/AccountLinkFlow.tsx": {
    flow: "Prove the other account and review and confirm the server's merge preview.",
    states: {
      credentialsAndConfirmation: [accountLinkFlowExisting("starts, proves, previews the roles gained and confirms with the preview hash")],
      factorEnrollmentRequired: [accountLinkFlowExisting("offers the emailed codes when the other account has no authenticator")],
      proofFailed: [accountLinkFlowExisting("shows the mismatch copy when the proof fails")],
      passkey: [accountLinkPasskeyExisting("checks the password, asks the device, then proves with the passkey instead of a code")],
      passkeyDismissal: [accountLinkPasskeyExisting("says nothing when the person closes the device sheet, and explains a missing passkey")],
      passkeyUnavailable: [accountLinkPasskeyExisting("hides the passkey choice where the browser has no passkeys")],
      mfaGrace: [accountLinkFlowExisting("explains the two-step grace window and leads with setting it up")],
      previewStale: [accountLinkFlowExisting("asks for a fresh preview when the server says it changed")],
      cancel: [accountLinkFlowExisting("cancels the link request on the server when the person leaves")],
      proofExpiredAndPending: [accountLinkFlowTest("posts a merge start once while pending and preserves the identifier on expiry")],
      ineligible: [accountLinkFlowTest("shows an ineligible account refusal")],
      alreadyMerged: [accountLinkFlowTest("shows the already-linked refusal")],
      gated: [accountLinkFlowTest("shows the tenant-gated merge refusal")],
      reauthentication: [accountLinkFlowTest("shows the merge reauthentication refusal")],
      missingIntent: [accountLinkFlowTest("shows canonical copy for a concealed merge intent")],
      outage: [accountLinkFlowTest("offers Retry for a merge start outage")],
      moduleOff: { na: "The global account link endpoints are governed by person and source eligibility." },
    },
  },
  "features/members/apiAccess/OAuthConsentPage.tsx": {
    flow: "Review an app's requested permissions and allow or deny them.",
    states: {
      allow: [oAuthConsentPageTest("allows once and returns to the app")],
      deny: [oAuthConsentPageTest("denies once and returns to the app")],
      anonymous: [oAuthConsentPageTest("reopens consent after the visitor signs in")],
      readOnly: [oAuthConsentPageTest("shows space_read_only on the consent page without Retry")],
      suspended: [oAuthConsentPageTest("shows space_suspended on the consent page without Retry")],
      concealed: [oAuthConsentPageTest("shows not_found on the consent page without Retry")],
      permission: [oAuthConsentPageTest("shows permission_denied on the consent page without Retry")],
      invalidRequest: [oAuthConsentPageTest("shows invalid on the consent page without Retry")],
      outage: [oAuthConsentPageTest("retries the same decision after an outage")],
      fieldErrors: { na: "The two decision buttons send a fixed boolean and the app supplies the authorization query." },
      destructive: { na: "Deny refuses this authorization request and does not revoke an existing grant." },
      version: { na: "The endpoint accepts a boolean consent decision with an OAuth authorization query." },
      moduleOff: { na: "Consent is an authorization endpoint and has no makerspace module gate." },
    },
  },
  "features/members/apiAccess/PersonalApiAccessPage.tsx": {
    flow: "Create a personal token, revoke a token or disconnect an authorized app.",
    states: {
      createAndPending: [personalApiAccessPageTest("creates a scoped token once, reveals the secret and refreshes tokens")],
      revoke: [personalApiAccessPageExisting("closes the dialog and refreshes the list after a revoke")],
      disconnectAndCancel: [personalApiAccessPageTest("disconnects an app only after confirmation, then refreshes both lists")],
      fields: [personalApiAccessPageTest("places a staff-space validation error on its field")],
      readOnly: [personalApiAccessPageTest("shows space_read_only when a token request is refused without Retry")],
      suspended: [personalApiAccessPageTest("shows space_suspended when a token request is refused without Retry")],
      concealedAndOutage: [personalApiAccessPageTest("closes a concealed revoke refusal and retries a service outage")],
      anonymous: [personalApiAccessPageExisting("signs a signed-out visitor in and reloads every list")],
      moduleOff: { na: "Token and connection management are person-wide rather than installed modules." },
      version: { na: "The create and revoke endpoints do not accept optimistic version parameters." },
    },
  },
  "features/members/calendarFeeds/CalendarFeedLink.tsx": {
    flow: "Create, rotate or revoke a private calendar link for the current account.",
    states: {
      create: [memberCalendarLinksExisting("reveals a new private link once, after the person confirms the bearer risk")],
      rotateAndRevoke: [calendarFeedLinkTest("rotates once, keeps the new credential out of the cache and revokes on confirmation")],
      ownerSwitch: [memberCalendarLinksExisting("drops a private link that arrives after the account switched away and back")],
      signedOut: [memberCalendarLinksExisting("hides private links while no account owns the session, but keeps the public calendar")],
      capabilityOff: [calendarFeedLinkTest("leaves the private feed disabled when its feature is off")],
      permissionAndOutage: [calendarFeedLinkTest("shows the feed permission refusal and only offers Retry on an outage")],
      fields: { na: "Issue and revoke have no editable request fields in any of the supported feed types." },
      version: { na: "Calendar credentials are replaced server-side without a client version parameter." },
    },
  },
  "features/members/certificates/certificateApi.ts": {
    flow: "Publish or hide the certificate holder's name and download certificate files.",
    states: {
      nameAndPending: [certificateApiTest("publishes the holder name once and updates the cached certificate")],
      renderingFailedRevoked: [certificateApiTest("only offers preparation before rendering and hides actions when revoked")],
      pdf: [certificateApiTest("requests the exact PDF endpoint and reloads the holder list")],
      pngAndShare: [certificateApiTest("downloads the PNG and the share image from their distinct routes")],
      concealed: [certificateApiTest("keeps the certificate name hidden when the write is concealed")],
      destructive: { na: "The holder name toggle is reversible and file downloads do not remove certificate data." },
      fields: { na: "Holder-name visibility accepts a fixed checkbox boolean and file actions send no editable fields." },
      version: { na: "Holder visibility and file endpoints do not consume an expected certificate revision." },
    },
  },
  "features/members/MemberAccountExports.tsx": {
    flow: "Request a subject data export and retrieve its signed download link.",
    states: {
      readyDownload: [memberAccountExisting("requests an export and shows a short-lived download link")],
      createAndPending: [memberAccountExportsTest("requests an export once and refreshes its status")],
      queuedRunningFailedExpired: [memberAccountExportsTest("shows queued, preparing and failed exports and hides unavailable download controls")],
      dailyLimit: [memberAccountExportsTest("shows the daily export limit without a Retry button")],
      expiredDownload: [memberAccountExportsTest("explains an export that expired after the list loaded")],
      membershipRequired: [memberAccountExportsTest("shows the export membership requirement without Retry")],
      storageOutage: [memberAccountExportsTest("retries unavailable download storage and opens the private link")],
      concealed: [memberAccountExportsTest("does not retry a concealed export download or offer a link")],
      memberAccountsOff: [memberAccountExisting("offers account self-export only with member_accounts on, even on the data deep link")],
      fields: { na: "Creating and downloading exports supply no member-entered fields." },
      destructive: { na: "Creating an export and preparing its download leave the subject records intact." },
      version: { na: "Both export actions are versionless and the download refers to its server-issued job ID." },
    },
  },
  "features/members/MemberAccountLifecycle.tsx": {
    flow: "Manage optional consent and request or withdraw staff-reviewed data erasure.",
    states: {
      consentLoading: [memberAccountLifecycleExisting("shows loading, not 'no consents', while the ledger loads")],
      consentOutage: [memberAccountLifecycleExisting("explains a failed read with Retry, and recovers")],
      refusal: [memberAccountLifecycleExisting("gives a refusal its message without Retry")],
      giveAndWithdraw: [memberAccountLifecycleTest("gives and withdraws consent using the returned ledger")],
      requestAndWithdraw: [memberAccountLifecycleTest("requests review once, then withdraws the open erasure request and refreshes")],
      erasureNote: [memberAccountLifecycleTest("keeps the erasure note after validation and associates it with the field")],
      featureOff: [memberAccountLifecycleTest("shows the disabled consent feature without offering controls")],
      alreadyRequested: [memberAccountLifecycleTest("An erasure request is already open.")],
      alreadyDecided: [memberAccountLifecycleTest("This request can no longer be withdrawn.")],
      destructive: { na: "Actual erasure requires separate staff approval and the member can withdraw or submit a fresh request." },
      version: { na: "Consents and erasure decisions use server-side state checks and have no expected version field." },
    },
  },
};
