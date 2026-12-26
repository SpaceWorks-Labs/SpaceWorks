import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { CenteredCardLayout } from "../../components/layouts";
import { LiveStatus } from "../../components/ui/LiveStatus";
import type { WalkInContactConfirmed } from "../../generated/api";
import { publicV1Request } from "../../lib/api";
import { useNoReferrer } from "./useNoReferrer";

// Read once from `#token=` and dropped from the address bar; it survives React's double state initialiser.
let held = "";
function takeToken() {
  if (window.location.hash) {
    held = new URLSearchParams(window.location.hash.replace(/^#/, "")).get("token") ?? "";
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }
  return held;
}

/**
 * The link a person recorded at the desk gets by e-mail (`/confirm-contact#token=...`, decision 2133). Pressing the button
 * lets loan reminders reach this address; opening the page changes nothing, and nobody is signed in.
 */
export function ConfirmContactPage() {
  useNoReferrer();
  const [token] = useState(takeToken);
  const confirm = useMutation({ mutationFn: () => publicV1Request<WalkInContactConfirmed>("/auth/walk-in-contact/confirm", {
    method: "POST", body: JSON.stringify({ token }) }), onSuccess: () => { held = ""; } });
  const home = { label: t`Go to the start page`, href: "/" };
  if (!token) return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Mail", tone: "warn" }} title={t`This link is incomplete`}
    body={t`Open the link from the e-mail again.`} primary={home} />;
  if (confirm.data) return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Check", tone: "success" }} title={t`Loan reminders are on`}
    body={<LiveStatus>{t`${ph({ space: confirm.data.space })} can now send receipts and reminders for what you borrow to this address.`}</LiveStatus>} primary={home} />;
  return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "Mail", tone: "accent" }} title={t`Get loan reminders by e-mail`}
    body={t`Confirm that this is your e-mail address. You then get receipts and reminders for what you borrow. This does not make an account.`}
    content={confirm.error ? <p role="alert" className="text-sm text-danger">{confirm.error instanceof Error ? confirm.error.message : t`Something went wrong. Try again.`}</p> : undefined}
    primary={{ label: t`Confirm this address`, pending: confirm.isPending, pendingLabel: t`Confirming…`, onClick: () => confirm.mutate() }} />;
}
