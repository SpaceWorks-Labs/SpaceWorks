import { t } from "@lingui/core/macro";
import { DangerZone, ErrorBlock, ErrorText, Field, StatusPill } from "../../components/ui";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { accountKey, endMembership, ownMembership } from "./memberAccountApi";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { LogoLoader } from "../../components/LogoLoader";
import { MemberRenewalPanel } from "./MemberRenewalPanel";
import { membershipStatusLabel } from "./membershipLabels";
import { MyGroupings } from "./MyGroupings";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

export function MemberAccountMembership({ makerspaceId, onLeft, selfService = true }: { makerspaceId: number; onLeft: () => void; selfService?: boolean }) {
  const [action, setAction] = useState<"cancel" | "leave" | null>(null);
  const [reason, setReason] = useState("");
  useUnsavedWork(Boolean(action) && reason !== "");
  const client = useQueryClient();
  const membershipKey = [...accountKey(makerspaceId), "membership"];
  const membership = useQuery({ queryKey: membershipKey, queryFn: () => ownMembership(makerspaceId), retry: false });
  const submitting = useRef(false);
  const change = useMutation({ mutationFn: () => endMembership(makerspaceId, action!, reason), onSuccess: (result) => {
    if (action === "cancel") client.setQueryData(membershipKey, result);
    void client.invalidateQueries({ queryKey: ["member"] });
    if (action === "leave") onLeft();
    setAction(null); setReason("");
  }, onSettled: () => { submitting.current = false; } });
  const submit = () => {
    if (!action || !reason.trim() || submitting.current) return;
    submitting.current = true;
    change.mutate();
  };
  const errors = placeFieldErrors(change.error, ["reason"]);
  const creditReview = membership.data?.renewal_credit_review_pending;
  const cancelled = Boolean(membership.data?.renewal_cancelled_at);
  const cancelDisabledReason = creditReview ? t`Renewal cancellation is under review`
    : cancelled ? t`Renewal is already cancelled` : change.isPending ? t`Updating membership` : undefined;
  // Rendered inside the account page's Membership settings section, which owns the card and the heading.
  return <div className="grid min-w-0 gap-3">
    {membership.isLoading ? <LogoLoader label={t`Loading membership…`} size={48} className="min-h-16 py-3" /> : null}
    {membership.data && !creditReview ? <MemberRenewalPanel makerspaceId={makerspaceId} /> : null}
    {membership.data && selfService ? <MyGroupings makerspaceId={makerspaceId} /> : null}
    {creditReview ? <LiveStatus className="text-sm text-ink">{t`Renewal cancellation is pending while staff check which credits were used. You do not need to take any action.`}</LiveStatus>
      : cancelled ? <LiveStatus className="text-sm text-ink">{t`Renewal is cancelled. Your current term remains available until it ends.`}</LiveStatus> : null}
    <p className="text-sm text-muted">{t`Cancel renewal to keep your current term. Leaving ends your membership immediately. Existing loans and payment records remain on file.`}</p>
    {membership.data ? <><div><StatusPill label={membership.data.status ? membershipStatusLabel(membership.data.status) : t`Membership`} /></div><DangerZone title={t`Cancel renewal`} consequence={t`Your current term stays available until it ends.`} action={{ label: t`Cancel renewal`, disabled: Boolean(cancelDisabledReason), disabledReason: cancelDisabledReason, onClick: () => { change.reset(); setAction("cancel"); } }} /><DangerZone title={t`Leave makerspace`} consequence={t`Membership ends immediately. Existing loans and payment records remain on file.`} action={{ label: t`Leave makerspace`, disabled: change.isPending, disabledReason: change.isPending ? t`Updating membership` : undefined, onClick: () => { change.reset(); setAction("leave"); } }} /></> : null}
    {action ? <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <Field label={t`Reason`} error={errors.on("reason")}><textarea className="desk-input w-full" required maxLength={1000} value={reason}
        disabled={change.isPending} onChange={(event) => { setReason(event.target.value); change.reset(); }} /></Field>
      <p className="text-sm text-ink">{action === "leave" ? t`Confirm that you want to leave this makerspace now.` : t`Confirm that you want to stop future renewal.`}</p>
      <div className="flex flex-wrap gap-2 [&>button]:flex-1 sm:[&>button]:flex-none"><button type="submit" className="desk-button-primary" disabled={!reason.trim() || change.isPending}>{action === "leave" ? t`Confirm leave` : t`Confirm cancellation`}</button><button type="button" className="desk-button" disabled={change.isPending} onClick={() => setAction(null)}>{t`Keep membership`}</button></div>
    </form> : null}
    <ErrorBlock error={membership.error} onRetry={() => void membership.refetch()} />
    {action && errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(change.error) ? submit : undefined} /> : null}
  </div>;
}
