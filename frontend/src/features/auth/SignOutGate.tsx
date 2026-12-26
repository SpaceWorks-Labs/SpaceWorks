import { t } from "@lingui/core/macro";
import { useState, type ReactNode } from "react";
import { CenteredCardLayout } from "../../components/layouts";
import { retrySignOut, useUnconfirmedSignOut } from "./signOut";

/** In place of the page after a sign-out the server did not confirm: the ordinary signed-out page would be untrue. */
export function SignOutGate({ children }: { children: ReactNode }) {
  const waiting = useUnconfirmedSignOut();
  const [trying, setTrying] = useState(false);
  if (!waiting) return children;
  const again = async () => {
    setTrying(true);
    try { await retrySignOut(); } finally { setTrying(false); }
  };
  return <CenteredCardLayout media={{ icon: "TriangleAlert", tone: "warn" }} title={t`Sign-out not confirmed`}
    body={trying ? t`Signing out…` : <p role="alert">{t`We couldn't confirm the sign-out. You may still be signed in on this device. Check the connection and try again.`}</p>}
    primary={{ label: t`Try again`, pending: trying, pendingLabel: t`Signing out…`, onClick: () => { void again(); } }}
    // A full load: the start page asks the server and shows the account while the sign-in still works.
    escape={{ label: t`Back to home`, disabled: trying, onClick: () => window.location.assign("/") }} state={{ status: "ready" }} />;
}
