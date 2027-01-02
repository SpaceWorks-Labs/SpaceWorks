import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ErrorBlock } from "../../../components/ui";
import { Field } from "../../../components/ui/Field";
import { formatMinorMoney } from "../../../lib/money";
import type { EventScope } from "../../events/stagedForms/privateQueries";
import { travelCategoryLabel } from "../../events/reimbursements/labels";
import { MinorAmountInput } from "../../forms/MinorAmountInput";
import { useClaimChoices, useClaimReview } from "./api";
import type { AllocationCommand, ClaimReviewDetail, ReviewLine } from "./types";

type Allocation = AllocationCommand["allocations"][number];
const OTHER_EVENT = "other-event";
const expenseLabel = (line: ReviewLine) => t`${ph({ category: travelCategoryLabel(line.category) })} · ${ph({ amount: formatMinorMoney(line.original_amount_minor, line.original_currency) })}`;

/** One share of a receipt: whose claim, which expense, how much. People are chosen by name; only a claim of
 * another event, which this event's lists cannot show, is entered by the references its review screen prints. */
export function ReceiptAllocationRow({ scope, claim, number, value, currency, onChange, onRemove }: {
  scope: EventScope; claim: ClaimReviewDetail; number: number; value: Allocation; currency: string;
  onChange: (next: Allocation) => void; onRemove: () => void;
}) {
  const [source, setSource] = useState(String(claim.id));
  const claims = useClaimChoices(scope);
  const other = source !== OTHER_EVENT && source !== String(claim.id);
  return <div className="grid gap-3 rounded-xl border border-line p-3">
    <ErrorBlock error={claims.error} onRetry={() => void claims.refetch()} />
    <Field label={t`Claim for allocation ${ph({ number })}`}><select className="desk-input" value={source} onChange={event => {
      const next = event.target.value; setSource(next);
      onChange({ ...value, claim_uuid: next === String(claim.id) ? claim.uuid : "", line_uuid: "" }); }}>
      <option value={claim.id}>{t`This claim (${ph({ name: claim.owner_label })})`}</option>
      {claims.data?.filter(row => row.id !== claim.id).map(row => <option key={row.id} value={row.id}>{t`${ph({ name: row.owner_label })} · ${ph({ amount: formatMinorMoney(row.claimed_minor, row.currency) })}`}</option>)}
      <option value={OTHER_EVENT}>{t`A claim of another event`}</option></select></Field>
    {source === OTHER_EVENT ? <>
      <Field label={t`Claim reference for allocation ${ph({ number })}`} hint={t`Printed on that claim's review screen.`}><input className="desk-input" required value={value.claim_uuid} onChange={event => onChange({ ...value, claim_uuid: event.target.value.trim() })} /></Field>
      <Field label={t`Expense reference for allocation ${ph({ number })}`}><input className="desk-input" required value={value.line_uuid} onChange={event => onChange({ ...value, line_uuid: event.target.value.trim() })} /></Field>
    </> : other ? <OtherClaimExpense key={source} scope={scope} claimId={Number(source)} number={number} value={value} onChange={onChange} />
      : <ExpenseSelect number={number} lines={claim.lines} value={value.line_uuid} onChange={line_uuid => onChange({ ...value, claim_uuid: claim.uuid, line_uuid })} />}
    <Field label={t`Original amount for allocation ${ph({ number })} (${ph({ originalCurrency: currency })})`}><MinorAmountInput required currency={currency} value={value.original_amount_minor}
      onChange={minor => onChange({ ...value, original_amount_minor: minor ?? Number.NaN })} /></Field>
    <button type="button" className="desk-button" onClick={onRemove}>{t`Remove allocation`}</button></div>;
}

function OtherClaimExpense({ scope, claimId, number, value, onChange }: { scope: EventScope; claimId: number; number: number; value: Allocation; onChange: (next: Allocation) => void }) {
  const claim = useClaimReview(scope, claimId);
  return <><ErrorBlock error={claim.error} onRetry={() => void claim.refetch()} />
    <ExpenseSelect number={number} loading={claim.isPending} lines={claim.data?.lines ?? []} value={value.line_uuid}
      onChange={line_uuid => onChange({ ...value, claim_uuid: claim.data?.uuid ?? "", line_uuid })} /></>;
}

function ExpenseSelect({ number, lines, value, loading = false, onChange }: { number: number; lines: ReviewLine[]; value: string; loading?: boolean; onChange: (lineUuid: string) => void }) {
  return <Field label={t`Expense for allocation ${ph({ number })}`}><select className="desk-input" required value={value} onChange={event => onChange(event.target.value)}>
    <option value="">{loading ? t`Loading expenses…` : t`Choose an expense`}</option>
    {lines.map(line => <option key={line.line_uuid} value={line.line_uuid}>{expenseLabel(line)}</option>)}</select></Field>;
}
