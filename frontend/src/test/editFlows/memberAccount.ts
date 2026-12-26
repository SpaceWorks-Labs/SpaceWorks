import type { AreaRegistry } from "./types";
import { flows as part1Flows } from "./memberAccount/part1";
import { flows as part2Flows } from "./memberAccount/part2";

export const registry: AreaRegistry = {
  area: "member-account",
  owner: "CONDITIONS-ALL",
  owns: [
    "features/accountActivity/InvitedStaffReview.tsx",
    "features/members/accountDeletionApi.ts",
    "features/members/AccountDeletionReauthentication.tsx",
    "features/members/accountLink/AccountLinkFlow.tsx",
    "features/members/apiAccess/OAuthConsentPage.tsx",
    "features/members/apiAccess/PersonalApiAccessPage.tsx",
    "features/members/calendarFeeds/CalendarFeedLink.tsx",
    "features/members/certificates/certificateApi.ts",
    "features/members/MemberAccountExports.tsx",
    "features/members/MemberAccountLifecycle.tsx",
    "features/members/MemberAccountMembership.tsx",
    "features/members/MemberAccountProfile.tsx",
    "features/members/MemberAccountSessions.tsx",
    "features/members/memberCard/api.ts",
    "features/members/MemberClaimRedemption.tsx",
    "features/members/MemberPhoneVerification.tsx",
    "features/members/MemberVerifierPanel.tsx",
    "features/members/PreparedCopyPage.tsx",
    "features/members/wallet/api.ts",
    "features/members/wallet/PhotoCleanup.tsx",
    "features/members/wallet/WalletPage.tsx",
  ],
  pendingCeiling: 0,
  flows: { ...part1Flows, ...part2Flows },
};
