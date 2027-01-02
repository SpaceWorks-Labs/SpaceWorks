import { t } from "@lingui/core/macro";
import { Wallet } from "lucide-react";
import { DashboardLayout } from "../../../components/layouts";
import { usePayoutDashboard } from "./api";
import { money } from "./format";
import type { FinanceScope } from "./types";
import { isRetryable } from "../../../lib/api/errors";

function Figures({ currency, rows }: { currency: string; rows: readonly (readonly [label: string, minor: number])[] }) {
  return <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{rows.map(([label, minor]) =>
    <div key={label}><dt className="text-sm text-muted">{label}</dt><dd className="text-lg font-semibold tabular-nums">{money(minor, currency)}</dd></div>)}</dl>;
}

export function PayoutDashboard({ scope }: { scope: FinanceScope }) {
  const query = usePayoutDashboard(scope);
  return <DashboardLayout header={{ eyebrow: t`Finance`, title: t`Event reimbursements`, subtitle: t`Approved, paid and unpaid reimbursements, separated by currency.` }}
    state={{ status: query.isPending ? "loading" : query.error ? "error" : "ready",
      error: isRetryable(query.error) ? (t`The finance dashboard could not be loaded.`) : (query.error instanceof Error ? query.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(query.error) ? () => { void query.refetch(); } : undefined }}
    stats={[]} main={[{ title: t`Currency balances`, empty: { message: t`No reimbursement balances yet.` },
      isEmpty: query.data?.currencies.length === 0, content: <div className="grid gap-6">
        {query.data?.currencies.map(row => <article key={row.currency} className="grid gap-4 rounded-2xl border border-line bg-panel p-5">
          <h3 className="flex items-center gap-2 font-semibold"><Wallet aria-hidden="true" size={20} />{row.currency}</h3>
          <Figures currency={row.currency} rows={[[t`Approved`, row.approved_minor], [t`Recorded paid`, row.paid_minor],
            [t`Approved, nothing paid yet`, row.approved_unpaid_minor], [t`Left on part-paid claims`, row.part_paid_remaining_minor],
            [t`On hold`, row.held_remaining_minor]]} />
          <h4 className="font-semibold">{t`Unpaid amounts by age`}</h4>
          <Figures currency={row.currency} rows={[[t`0 to 7 days`, row.ageing_0_7_minor], [t`8 to 30 days`, row.ageing_8_30_minor],
            [t`31 days or more`, row.ageing_31_plus_minor]]} />
        </article>)}
      </div> }]} />;
}
