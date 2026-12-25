import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { safeReturnPath } from "../inventory/publicInventory/cartHandoff";
import { LegacyPasswordResetForm } from "../auth/LegacyPasswordResetForm";
import { PasswordRecoveryFlow } from "../auth/PasswordRecoveryFlow";
import { ACCOUNT_LINK_PREFIX, AccountLinkForm } from "../auth/AccountLinkForm";

/** The walk-in's account link (decision 2136), read once and then taken out of the address bar. */
function useAccountLink() {
  const [token] = useState(() => {
    const hash = window.location.hash;
    if (!hash.startsWith(ACCOUNT_LINK_PREFIX)) return "";
    try { return decodeURIComponent(hash.slice(ACCOUNT_LINK_PREFIX.length)); } catch { return ""; }
  });
  useEffect(() => {
    if (token) window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }, [token]);
  return token;
}

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const hasLegacyLink = searchParams.has("uid") && searchParams.has("token");
  const accountLink = useAccountLink();
  if (accountLink) return <AccountLinkForm token={accountLink} />;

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
