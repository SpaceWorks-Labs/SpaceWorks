import type { AreaRegistry } from "./types";
import { flows as part1Flows } from "./account/part1";
import { flows as part2Flows } from "./account/part2";

export const registry: AreaRegistry = {
  area: "account",
  owner: "CONDITIONS-ALL",
  owns: [
    "features/accountSavedDetails/ResumeVault.tsx",
    "features/accountSavedDetails/SavedDetailEditor.tsx",
    "features/accountSavedDetails/SavedDetailsExport.tsx",
    "features/auth/AccountRestorePage.tsx",
    "features/auth/AccountRestorePhone.tsx",
    "features/auth/AccountRestoreSocial.tsx",
    "features/auth/KnownDevicesList.tsx",
    "features/auth/LinkedSignInList.tsx",
    "features/auth/MfaAccountPage.tsx",
    "features/auth/MfaEmailCodeResend.tsx",
    "features/auth/MfaFlow.tsx",
    "features/auth/passkeys/EnrolPasskeyInPlace.tsx",
    "features/auth/passkeys/PasskeyList.tsx",
    "features/auth/PasswordlessMfaProof.tsx",
    "features/auth/PhoneSignInStep.tsx",
    "features/auth/ReauthenticationDialog.tsx",
    "features/auth/ReauthenticationReturn.tsx",
    "features/auth/StaffInvitationAcceptPage.tsx",
    "features/organizationLeave/OrganizationLeaveCard.tsx",
    "features/profile/accountPhoto/profilePhotoApi.ts",
    "features/profile/edit/achievementsApi.ts",
    "features/profile/edit/profileEditApi.ts",
    "features/profile/username/ChooseUsernameGate.tsx",
    "features/walletCredentials/WalletCredentialsCard.tsx",
  ],
  pendingCeiling: 0,
  flows: { ...part1Flows, ...part2Flows },
};
