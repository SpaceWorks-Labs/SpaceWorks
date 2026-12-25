import { t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { staffRequest, StructuredApiError } from "../../lib/api";

function refusalText(code: string) {
  switch (code) {
    case "email_not_configured": return t`No mail server is set up yet. Fill in the fields below and save, then send the test.`;
    case "email_probe_not_accepted": return t`The test was not sent. Check the server, port, security, user name, password and sender address.`;
    case "no_account_email": return t`Your own account has no email address, so there is nowhere to send the test.`;
    default: return t`The test did not complete. Try again.`;
  }
}

/** Sends one message through the saved platform email to the signed-in superadmin (persona-fx-backup F6). */
export function PlatformEmailTest({ unsaved }: { unsaved: boolean }) {
  const test = useMutation({ mutationFn: () => staffRequest<void>("/admin/platform/email-settings/test", { method: "POST" }) });
  // A 422 carries the same result body: the test ran and was refused.
  const refused = test.error instanceof StructuredApiError && test.error.status === 422 ? String((test.error.body as { code?: string }).code ?? "") : "";
  const limited = test.error instanceof StructuredApiError && test.error.status === 429;
  return <div className="grid justify-items-start gap-2">
    <button type="button" className="desk-button" disabled={unsaved || test.isPending} onClick={() => test.mutate()}>
      {test.isPending ? <><BoxArt size={16} mono />{t`Sending test…`}</> : t`Send a test email to me`}</button>
    <p className="text-sm text-muted">{unsaved ? t`Save your changes first. The test uses the saved settings.` : t`The test goes to your own account's email address.`}</p>
    {test.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`The mail server took the test message. Check your inbox and the spam folder.`}</LiveStatus> : null}
    {test.error ? <p role="alert" className="text-sm text-danger">{limited ? t`Too many tests. Try again in an hour.` : refusalText(refused)}</p> : null}
  </div>;
}
