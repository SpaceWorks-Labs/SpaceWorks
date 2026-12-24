import { useSearchParams } from "react-router-dom";

import { safeReturnPath } from "../inventory/publicInventory/cartHandoff";
import { LegacyPasswordResetForm } from "../auth/LegacyPasswordResetForm";
import { PasswordRecoveryFlow } from "../auth/PasswordRecoveryFlow";

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const hasLegacyLink = searchParams.has("uid") && searchParams.has("token");

  // Remove this branch only after the last legacy link issuance time plus
  // PASSWORD_RESET_TIMEOUT; release count is not a safe coexistence clock.
  if (hasLegacyLink) {
    return (
      <LegacyPasswordResetForm
        uid={searchParams.get("uid") ?? ""}
        token={searchParams.get("token") ?? ""}
      />
    );
  }

  // Back to the page the person came from; without one, where every person's account lives (screens-08-r2 F2).
  return <PasswordRecoveryFlow signInHref={safeReturnPath(searchParams.get("return")) ?? "/member"} />;
}
