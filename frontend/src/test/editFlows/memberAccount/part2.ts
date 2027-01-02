import type { EditFlow, TestRef } from "../types";

const test = (path: string) => (title: string): TestRef => `features/members/${path}.test.tsx > ${title}`;
const memberAccountMembershipExisting = test("MemberAccountMembership.states");
const memberAccountMembershipExisting2 = test("MemberAccountMembership.cx4");
const memberAccountMembershipTest = test("__conditions__/MemberAccountMembership.conditions");
const memberAccountExisting = test("MemberAccount");
const memberAccountProfileTest = test("__conditions__/MemberAccountProfile.conditions");
const memberAccountSessionsTest = test("__conditions__/MemberAccountSessions.conditions");
const memberCardPanelExisting = test("MemberCardPanel");
const memberCardApiTest = test("memberCard/__conditions__/memberCardApi.conditions");
const memberClaimRedemptionTest = test("__conditions__/MemberClaimRedemption.conditions");
const memberPhoneVerificationTest = test("__conditions__/MemberPhoneVerification.conditions");
const memberVerifierPanelTest = test("__conditions__/MemberVerifierPanel.conditions");
const walletApiTest = test("wallet/__conditions__/walletApi.conditions");
const walletGapExisting = test("wallet/walletGap");
const photoCleanupTest = test("wallet/__conditions__/PhotoCleanup.conditions");

export const flows: Readonly<Record<string, EditFlow>> = {
  "features/members/MemberAccountMembership.tsx": {
    flow: "Cancel future renewal or leave the makerspace after giving a reason and confirming.",
    states: {
      loading: [memberAccountMembershipExisting("loading: shows the loading label and no destructive controls yet")],
      unavailableMembership: [memberAccountMembershipExisting("permission denied / error: the refusal is announced and no cancel or leave control is offered")],
      alreadyCancelled: [memberAccountMembershipExisting("already cancelled: says so and the cancel-renewal button is disabled with its reason")],
      cancelRenewal: [memberAccountMembershipExisting("cancel renewal needs a reason before it can be confirmed, then posts it once")],
      leaveAndCancel: [memberAccountMembershipExisting("leave: confirming calls onLeft; Keep membership closes the form without any request")],
      moduleOff: [memberAccountMembershipExisting2("module-off exposes neither cancellation nor leave controls")],
      pendingSubmit: [memberAccountMembershipExisting2("a pending cancellation disables repeat confirmation and keeps membership until the response")],
      lastManager: [memberAccountMembershipTest("shows the last-manager refusal and preserves the reason")],
      fields: [memberAccountMembershipTest("shows membership reason validation on the reason field")],
      outageAndCache: [memberAccountMembershipTest("retries a leave outage and invalidates dependent member queries on success")],
      version: { na: "The server locks the active membership and accepts a reason without an expected version." },
    },
  },
  "features/members/MemberAccountProfile.tsx": {
    flow: "Edit member contact fields without changing verified sign-in methods.",
    states: {
      allowedAndEditable: [memberAccountExisting("edits member profile fields and refreshes the query")],
      unavailableRead: [memberAccountExisting("shows profile failures without submitting fabricated profile values")],
      identityRefresh: [memberAccountExisting("replaces a stale profile draft when fresh server data arrives")],
      pendingAndCache: [memberAccountProfileTest("blocks a second profile submit while saving and reloads the server profile")],
      fieldError: [memberAccountProfileTest("places profile validation beside the field and keeps the draft")],
      permission: [memberAccountProfileTest("explains profile permission_denied without Retry")],
      featureOff: [memberAccountProfileTest("explains profile feature_disabled without Retry")],
      concealed: [memberAccountProfileTest("explains profile not_found without Retry")],
      outage: [memberAccountProfileTest("retries a failed profile save with the existing draft")],
      destructive: { na: "This patch changes editable contact values without deleting any records or credentials." },
      version: { na: "The profile serializer accepts only contact fields, with no expected version input." },
    },
  },
  "features/members/MemberAccountSessions.tsx": {
    flow: "Review active sessions and confirm revocation of the current or another session.",
    states: {
      current: [memberAccountExisting("revokes the selected current session and reports sign-out")],
      remoteCancelAndPending: [memberAccountSessionsTest("confirms a remote revoke, sends it once, and refreshes sessions")],
      permission: [memberAccountSessionsTest("shows the sessions permission refusal without controls")],
      featureOff: [memberAccountSessionsTest("shows the disabled sessions feature without controls")],
      concealed: [memberAccountSessionsTest("keeps remote revoke refusals inside the dialog without Retry")],
      outage: [memberAccountSessionsTest("retries a revocation outage inside the confirmation")],
      fields: { na: "Revocation uses an existing session ID and sends no user-editable request body." },
      version: { na: "The server scopes the session by owner and identifier without a version parameter." },
    },
  },
  "features/members/memberCard/api.ts": {
    flow: "Save the printed card name, manage the card photo and open a watermarked card preview.",
    states: {
      noCard: [memberCardPanelExisting("tells a member with no card to ask the front desk")],
      revoked: [memberCardPanelExisting("names the space with a translated default and says a revoked card was revoked (ID-6)")],
      rename: [memberCardPanelExisting("saves an edited printed name")],
      uploadConsent: [memberCardPanelExisting("refuses to upload a photo until consent is given, then completes both steps")],
      removePhoto: [memberCardApiTest("removes the card photo and invalidates the member card"),
        "features/members/memberCard/__conditions__/CardPhotoRemoval.conditions.test.tsx > explains member card photo removal and only sends DELETE after confirmation"],
      preview: [memberCardApiTest("opens the authenticated watermarked preview once")],
      concealedRename: [memberCardApiTest("keeps a proposed card name when a missing card refuses the write")],
      version: { na: "Card name and photo routes use server-owned identifiers without an expected version." },
    },
  },
  "features/members/MemberClaimRedemption.tsx": {
    flow: "Redeem a desk-issued claim for a bounded session in the selected makerspace.",
    states: {
      allowedAndPending: [memberClaimRedemptionTest("posts a claim once while pending and evicts the former account cache")],
      invalidOrExpired: [memberClaimRedemptionTest("shows the invalid claim refusal without Retry or a new session")],
      concealed: [memberClaimRedemptionTest("shows canonical copy for a concealed claim space")],
      readOnly: [memberClaimRedemptionTest("shows the read-only claim space refusal")],
      outage: [memberClaimRedemptionTest("retries a claim after a network outage")],
      role: { na: "The backend admission door is anonymous and authority comes from the issued claim." },
      destructive: { na: "Claim redemption starts a bounded session, with no deletion or termination of records." },
      version: { na: "The claim code itself is the one-time proof and there is no expected version input." },
    },
  },
  "features/members/MemberPhoneVerification.tsx": {
    flow: "Send an SMS proof and bind a verified phone number to the account.",
    states: {
      sendVerifyAndPending: [memberPhoneVerificationTest("sends one code, verifies that number and refreshes notification channels")],
      numberField: [memberPhoneVerificationTest("places phone validation on the number and does not offer Retry")],
      invalidCode: [memberPhoneVerificationTest("keeps the entered code when the server rejects it")],
      smsOff: [memberPhoneVerificationTest("preserves the typed number when phone sign-in is unavailable")],
      outage: [memberPhoneVerificationTest("offers Retry when the phone service is down")],
      destructive: { na: "Verification links a number after proving control and does not unlink a sign-in method." },
      version: { na: "The phone challenge identifies the proof and the routes have no expected version field." },
    },
  },
  "features/members/MemberVerifierPanel.tsx": {
    flow: "Verify or remove verification for a member identified by their membership ID.",
    states: {
      allowedPendingAndConfirmation: [memberVerifierPanelTest("verifies once, confirms before removal and refreshes member data")],
      permission: [memberVerifierPanelTest("shows permission_denied when verifying without Retry")],
      concealed: [memberVerifierPanelTest("shows not_found when verifying without Retry")],
      moduleOff: [memberVerifierPanelTest("explains member verification being disabled without Retry")],
      outage: [memberVerifierPanelTest("retries the same verification after an outage")],
      version: { na: "Verification updates the selected membership directly and has no expected version field." },
    },
  },
  "features/members/wallet/api.ts": {
    flow: "Change card settings, rotate its link, email the card, request a wallet pass or accept an invitation.",
    states: {
      settings: [walletApiTest("patches card privacy settings and caches the server response for that card")],
      rotate: [walletApiTest("rotates the check link and invalidates the card list"),
        "features/members/wallet/__conditions__/WalletWrites.conditions.test.tsx > cancels link rotation without sending a write, then confirms and retries an outage"],
      email: [walletApiTest("emails the default or requested card format with the exact body")],
      wallet: [walletApiTest("requests the wallet pass, reads the result, and opens it")],
      invite: [walletApiTest("accepts the invite using the card ID and the supplied token")],
      emailModuleOffAndConcealedInvite: [walletApiTest("keeps exact typed wallet API refusals for callers")],
      writeOutageAndRefusal: ["features/members/wallet/__conditions__/WalletWrites.conditions.test.tsx > retries a network outage and withholds Retry on a 403 for %s"],
      photoUploadOutageAndRefusal: ["features/members/wallet/__conditions__/CardPhotoSection.conditions.test.tsx > retries a consented wallet photo after storage failure and withholds Retry after attach is refused"],
      version: { na: "Wallet writes use existing card or invite IDs and carry no revision parameter." },
    },
  },
  "features/members/wallet/WalletPage.tsx": {
    flow: "Open My cards and download the selected card as a PDF or PNG.",
    states: {
      identityOutage: ["features/members/wallet/wallet.ui.test.tsx > renders and retries a non-401 identity outage on %s"],
      downloadsBothFormats: ["features/members/wallet/__conditions__/WalletWrites.conditions.test.tsx > downloads PDF and PNG with the card number and leaves wallet queries intact"],
      downloadRequestPendingAndRefusal: ["features/members/wallet/wallet.ui.test.tsx > guards both wallet downloads and shows the exact download refusal"],
      revokedAndDownloadOutage: ["features/members/wallet/__conditions__/WalletWrites.conditions.test.tsx > keeps revoked downloads hidden and retries the originally chosen format on an outage"],
      emailAndWalletOutage: ["features/members/wallet/__conditions__/WalletWrites.conditions.test.tsx > retries a network outage and withholds Retry on a 403 for %s"],
      fieldsAndVersion: { na: "The download sends a card identifier and file format only and stores no cache data." },
      destructive: { na: "Downloading a card produces a file without changing the card." },
    },
  },
  "features/accountActivity/InvitedStaffReview.tsx": {
    flow: "Remove a staff role that came from an invitation sent while the account was not safe.",
    states: {
      "second press, changed since, protected manager and lost standing": ["features/accountActivity/SecurityActivityPage.test.tsx > lists who was invited while the account was not safe and removes a role only after a second press"],
      "server refusal and retry": ["features/accountActivity/SecurityActivityPage.test.tsx > keeps the invited person listed, shows the server's refusal and lets the owner try again"],
      fields: { na: "The owner confirms a removal by name and has no form fields." },
    },
  },
  "features/members/PreparedCopyPage.tsx": {
    flow: "Download the one copy of personal data that the operator prepared.",
    states: {
      ready: ["features/members/PreparedCopyPage.test.tsx > downloads the one file the link names and asks the space for nothing else"],
      refusedOrSignedOut: ["features/members/PreparedCopyPage.test.tsx > shows why the server refuses a file, and asks for a sign-in first"],
      fields: { na: "The page asks for a download link by the job in its address and has no form fields." },
      version: { na: "A finished file has no revision." },
    },
  },
  "features/members/wallet/PhotoCleanup.tsx": {
    flow: "Preview a cleaned card photo and choose it or keep the original.",
    states: {
      unavailable: [walletGapExisting("is hidden when the server has no clean-up model or the card has no photo")],
      keepOriginal: [walletGapExisting("shows the candidate and lets the holder keep their original")],
      running: [walletGapExisting("waits for a running job without real timers")],
      replaceAndPending: [photoCleanupTest("confirms replacing the original, sends one decision and refreshes every card view")],
      failedJob: [photoCleanupTest("explains a failed cleanup and can start a fresh job")],
      notConfigured: [photoCleanupTest("shows missing cleanup configuration without Retry")],
      concealed: [photoCleanupTest("shows a concealed stale candidate refusal within the confirmation")],
      fields: { na: "The holder chooses between photos using a server-provided job identifier and has no form fields." },
      version: { na: "The candidate is tied to a job ID and the decision sends no expected version." },
    },
  },
};
