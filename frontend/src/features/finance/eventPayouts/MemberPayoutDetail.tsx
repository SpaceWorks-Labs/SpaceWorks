import { ph, t } from "@lingui/core/macro";
import { payoutEligibilityLabel, payoutStateLabel } from "./labels";
import { DetailLayout } from "../../../components/layouts";
import { StructuredApiError } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { useMemberPayout } from "./api";
import { CommandResultProvider } from "./CommandResult";
import { money, scopeIdentity } from "./format";
import { PayeeCollection } from "./PayeeCollection";
import { PayeeFilesSection } from "./PayeeFiles";
import { PayeeReveal } from "./PayeeReveal";
import { PayoutHistory } from "./PayoutHistory";
import { collectedPayee, permits } from "./types";

export function MemberPayoutDetail({ actorId, id, backHref }: { actorId: number; id: string; backHref?: string }) {
  const query = useMemberPayout(actorId, id);
  const row = query.data;
  const payee = collectedPayee(row?.payee);
  // Decision 588: only an outage (5xx, 429, no response) offers Retry; a 404 or a refusal keeps the way back to the history.
  return <DetailLayout title={row?.event_title ?? t`Your reimbursement`} status={row ? payoutStateLabel(row.state) : undefined}
    back={backHref ? { label: t`Your reimbursements`, href: backHref } : undefined}
    state={{ status: query.isPending ? "loading" : query.error ? "error" : "ready", error: query.error instanceof StructuredApiError && query.error.status === 404
      ? t`We couldn't find this reimbursement in your account.` : isRetryable(query.error) ? t`Your reimbursement could not be loaded.` : query.error?.message,
      onRetry: query.error && isRetryable(query.error) ? () => { void query.refetch(); } : undefined }}
    main={row ? <div className="grid gap-6"><CommandResultProvider key={`${scopeIdentity(actorId)}:${id}`}><div key={`${scopeIdentity(actorId)}:${id}:${row.version}`} className="grid gap-6">
      <p>{t`${ph({ approved: money(row.approved_minor, row.currency) })} approved · ${ph({ paid: money(row.effective_paid_minor, row.currency) })} recorded paid · ${ph({ remaining: money(row.remaining_minor, row.currency) })} remaining`}</p>
      <p>{t`Eligibility: ${ph({ eligibility: payoutEligibilityLabel(row.eligibility_status) })}`}</p>
      {payee ? <p>{payee.masked_details} · {payee.verified ? t`Routing verified` : t`Routing awaiting review`}</p> : null}
      {permits(row, "payee_submit") || permits(row, "payee_delete") ? <PayeeCollection actorId={actorId} payout={row} />
        : <p>{t`Payment routing is not currently requested.`}</p>}
      <PayeeReveal actorId={actorId} obligationId={id} version={row.version} allowed={permits(row, "payee_reveal")}
        reasonCodes={row.reason_codes?.reveal_payee} />
      <PayoutHistory entries={row.entries} />
    </div></CommandResultProvider>
      {/* Outside the version-keyed block: each file command bumps the obligation version, and the
          files uploaded in this window must survive that refetch. Keyed by the owner and payee revision. */}
      <PayeeFilesSection key={`${scopeIdentity(actorId)}:${id}`} actorId={actorId} payout={row} />
    </div> : null} />;
}
