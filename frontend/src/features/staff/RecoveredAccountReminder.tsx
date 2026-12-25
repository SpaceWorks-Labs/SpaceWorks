import { t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";
import { Callout } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { actionErrorText } from "./platformSpaces/ActionDialog";
import { enrolmentHref } from "./StaffGateScreens";

/** After a recovery on the server: stays until a second step is set up again or the person chooses to go without it. */
export function RecoveredAccountReminder({ onChanged }: { onChanged: () => unknown }) {
  const dismiss = useMutation({
    mutationFn: () => staffRequest("/auth/me", { method: "PATCH", body: JSON.stringify({ dismiss_mfa_reminder: true }) }),
    onSuccess: () => onChanged(),
  });
  return <div className="mb-4 grid gap-2">
    <Callout size="banner" tone="warn" lead={t({ id: "staff.recovered.lead", message: "Only your password protects this account" })}
      body={t({ id: "staff.recovered.body", message: "Its second step was removed when the account was recovered on the server. Set up two-step sign-in again." })}
      action={{ label: t({ id: "staff.recovered.setUp", message: "Set up two-step sign-in" }), href: enrolmentHref() }} />
    <button type="button" className="desk-link min-h-11 justify-self-start text-sm" disabled={dismiss.isPending} onClick={() => dismiss.mutate()}>
      {dismiss.isPending ? t`Saving…` : t({ id: "staff.recovered.dismiss", message: "Go on without it and hide this reminder" })}</button>
    {dismiss.error ? <p role="alert" className="text-sm text-danger">{actionErrorText(dismiss.error)}</p> : null}
  </div>;
}
