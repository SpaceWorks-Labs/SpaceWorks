import { t } from "@lingui/core/macro";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";
import { Link } from "react-router-dom";
import { UserMenu } from "../../components/shell/UserMenu";
import { memberRequest } from "../../lib/api";
import { signOut } from "../auth/signOut";
import { getSessionOwner } from "../../lib/api/sessionTokens";
import { onSessionCleared } from "../../lib/api/sessionContext";
import { isRetryable } from "../../lib/api/errors";
import { useRestoreMemberSession } from "../inventory/useRestoreMemberSession";

/**
 * Identity is server verified; this menu grants no tenant authority. After a load the page's memory is empty while the
 * cookie may still work, so a browser the server knows a session of asks once, and "Sign in" comes back only when the
 * server refuses (screens-08-r5 F1). A visitor without a session asks nothing.
 */
export function HubAccount() {
  const mayBeSignedIn = useRestoreMemberSession(true);
  const owner = useSyncExternalStore(onSessionCleared, () => getSessionOwner("person"), () => "");
  const client = useQueryClient();
  const account = useQuery({ queryKey: ["hub-account", owner], enabled: Boolean(owner),
    queryFn: () => memberRequest<{ id: number; display_name?: string; username?: string }>("/auth/me"), retry: false });
  if (!owner || !account.data || String(account.data.id) !== owner || account.isError) {
    const unsure = owner ? account.isPending || (account.isError && isRetryable(account.error)) : mayBeSignedIn;
    return <Link to="/member" className="desk-button whitespace-nowrap">{unsure ? t`My account` : t`Sign in`}</Link>;
  }
  return <UserMenu above={false} compact user={{ name: account.data.display_name || account.data.username || t`Account`,
    menu: [{ label: t`My account`, href: "/member" }, { label: t`Account & two-step sign-in`, href: "/mfa" }],
    onSignOut: () => { void signOut("person", { clear: () => client.removeQueries({ queryKey: ["hub-account"] }) }); } }} />;
}
