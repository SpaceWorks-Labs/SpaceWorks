import { t } from "@lingui/core/macro";
import { CenteredCardLayout } from "../../components/layouts";

/**
 * UX-D (1.0.0 audit, restricted and suspended accounts): what the staff console shows a person whose account
 * staff restricted or suspended. The server keeps them out of every staff screen (decision 260/361), but they
 * may still see and pay what they owe in their member area, so that is the way out; signing out is the other.
 */
export function AccountLimitedPage({ state, detail, memberHref, onSignOut }: {
  state: "restricted" | "suspended"; detail: string; memberHref: string; onSignOut: () => void;
}) {
  return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "CircleSlash", tone: "warn" }}
    title={state === "restricted" ? t`Your account is restricted` : t`Your account is suspended`}
    body={<>
      {detail ? <p>{detail}</p> : null}
      <p className="mt-2">{t`Staff screens are closed while your account is limited. You can still see and pay what you owe in your member area. Contact the makerspace to restore access.`}</p>
    </>}
    primary={{ label: t`Open my payments`, href: memberHref }}
    escape={{ label: t`Sign out`, onClick: onSignOut }} />;
}
