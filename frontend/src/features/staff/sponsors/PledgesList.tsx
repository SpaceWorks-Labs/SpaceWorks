import { LogoLoader } from "../../../components/LogoLoader";
import { formatDate } from "../../../lib/format";
import { isRetryable } from "../../../lib/api/errors";
import { formatMoney } from "../../../lib/money";
import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useState } from "react";
import { ConfirmDialog, EmptyState, ErrorBlock, ListRow, StatusPill } from "../../../components/ui";
import { donationStaffApi, donationStaffKeys, type StaffPledge } from "./staffDonationsApi";
import { fundraisingError, pledgePeriodLabel, pledgeStatusLabel } from "./staffSponsorsApi";

const TONE = { active: "success", paused: "warn", cancelled: "neutral" } as const;

function PledgeActions({ makerspaceId, pledge }: { makerspaceId: number; pledge: StaffPledge }) {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const change = useMutation({
    mutationFn: (action: "pause" | "resume" | "cancel") => donationStaffApi.changePledge(makerspaceId, pledge.id, action),
    onSuccess: () => void client.invalidateQueries({ queryKey: donationStaffKeys.pledges(makerspaceId) }),
  });
  if (pledge.status === "cancelled") return null;
  return <div className="grid justify-items-end gap-1"><div className="flex gap-2">
    <button type="button" className="desk-button-ghost" disabled={change.isPending}
      onClick={() => change.mutate(pledge.status === "active" ? "pause" : "resume")}>{change.isPending ? t`Saving…` : pledge.status === "active" ? t`Pause` : t`Resume`}</button>
    <button type="button" className="desk-button-ghost" disabled={change.isPending}
      onClick={() => setConfirming(true)}>{t`Cancel`}</button>
  </div>{change.error ? <p role="alert" className="text-xs text-danger">{fundraisingError(change.error)}</p> : null}
    <ConfirmDialog open={confirming} tone="danger" title={t`Cancel this pledge?`} confirmLabel={t`Cancel pledge`} cancelLabel={t`Keep pledge`}
      message={t`The giver gets no more payment reminders and this cannot be undone. Gifts already raised stay as they are.`}
      onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); change.mutate("cancel"); }} /></div>;
}

/** Recurring pledges: each period raises one charge the giver pays. Nothing is taken automatically. */
export function PledgesList({ makerspaceId, canRecord }: { makerspaceId: number; canRecord: boolean }) {
  const pledges = useQuery({ queryKey: donationStaffKeys.pledges(makerspaceId), queryFn: () => donationStaffApi.pledges(makerspaceId) });
  if (pledges.error) return <ErrorBlock error={new Error(fundraisingError(pledges.error))} resource={t`Pledges`}
    onRetry={isRetryable(pledges.error) ? () => void pledges.refetch() : undefined} />;
  if (pledges.isLoading) return <LogoLoader label={t`Loading pledges…`} size={48} className="min-h-16 py-3" />;
  if (!pledges.data?.length) return <EmptyState message={t`No pledges yet.`} />;
  return <div className="grid gap-3">{pledges.data.map(pledge => <ListRow key={pledge.id}
    title={t`${ph({ pledgeAmount: formatMoney(pledge.amount, pledge.currency) })} ${ph({ pledgePeriodLabel: pledgePeriodLabel(pledge.interval) })} · ${ph({ donorName: pledge.donor_name || t`Guest` })}`}
    identity={{ kind: "date", date: pledge.next_due_on }}
    meta={[pledge.campaign_name, pledge.status === "active" ? t`Next on ${ph({ nextDueOn: formatDate(`${pledge.next_due_on}T00:00:00`) })}` : "",
      pledge.wants_tax_receipt ? t`Tax receipt wanted` : ""].filter(Boolean).join(" · ")}
    right={<div className="grid justify-items-end gap-2"><StatusPill label={pledgeStatusLabel(pledge.status)}
      tone={TONE[pledge.status]} />{canRecord ? <PledgeActions makerspaceId={makerspaceId} pledge={pledge} /> : null}</div>} />)}</div>;
}
