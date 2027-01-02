import { ph, t } from "@lingui/core/macro";
import { DataTable, StatusPill } from "../../../components/ui";
import { STICKY_FIRST_COLUMN } from "../matrixColumns";
import { SelectedReportPanel as Panel } from "./OperationsReportSelection";
import { BarChart, DataState, PieChart } from "./OperationsReportsParts";
import { useStaffGet } from "./shared";
import { formatMoney, paymentStatusLabel, paymentSubjectLabel, settlementMethodLabel } from "../paymentsApi";
import { isRetryable } from "../../../lib/api/errors";

type PaymentReportRow = {
  makerspace_id?: number;
  currency: string;
  subject_type: string;
  status: string;
  settlement_method: string;
  payment_count: number;
  amount_total: string;
  outstanding_amount: string;
  refunded_amount: string;
};

type PaymentReport = { typed_rows: PaymentReportRow[] };

export function OperationsReportsPayments({ analyticsBase, scopeKey, startDate, endDate, enabled, makerspaceName }: {
  analyticsBase: string; scopeKey: number | "all"; startDate: string; endDate: string;
  enabled: boolean; makerspaceName: (id: number) => string;
}) {
  const query = new URLSearchParams();
  if (startDate) query.set("start", startDate);
  if (endDate) query.set("end", endDate);
  const report = useStaffGet<PaymentReport>(
    ["operations-report", "payment-reconciliation", scopeKey, startDate, endDate],
    `${analyticsBase}/payment-reconciliation?${query.toString()}`,
    enabled,
  );
  const rows = report.data?.typed_rows ?? [];

  return (
    <Panel title={t`Payment reconciliation`}>
      <p className="mb-3 text-xs text-muted">{t`Private totals are grouped by makerspace, currency, subject, and status. Pending payments remain visible across date ranges.`}</p>
      <DataState loading={report.isLoading} error={report.error} onRetry={isRetryable(report.error) ? () => void report.refetch() : undefined} empty={!rows.length}>
        {scopeKey === "all" ? (
          <div className="space-y-5">
            {paymentGroups(rows).map(([makerspaceId, group]) => (
              <section key={makerspaceId} className="rounded-md border border-line p-4">
                <h3 className="eyebrow">{makerspaceName(makerspaceId)}</h3>
                <PaymentChart rows={group} />
                <PaymentTable rows={group} />
              </section>
            ))}
          </div>
        ) : <><PaymentChart rows={rows} /><PaymentTable rows={rows} /></>}
      </DataState>
    </Panel>
  );
}

function PaymentChart({ rows }: { rows: PaymentReportRow[] }) {
  return <div className="mt-3 space-y-4">{currencyGroups(rows).map(([currency, group]) => (
    <section key={currency} className="rounded-md border border-line p-3">
      <h4 className="eyebrow">{currency.toUpperCase()}</h4>
      <div className="mt-2 grid gap-4 lg:grid-cols-2">
        <BarChart rows={group.map((row) => ({ label: paymentStatusLabel(row.status), value: row.payment_count }))} valueLabel={t`payments`} />
        <BarChart rows={group.map((row) => ({ label: paymentStatusLabel(row.status), value: Number(row.amount_total) }))} valueLabel={t`${ph({ currency: currency.toUpperCase() })} total`} />
      </div>
      {/* Where settled money actually came from -- cash vs UPI vs card -- which is what
          reconciles against a physical cash box. Only settled rows carry a method, so a
          space that has collected nothing yet simply gets no slice. */}
      {methodSlices(group).length ? (
        <div className="mt-4">
          <h5 className="eyebrow">{t`Settled by method`}</h5>
          <PieChart rows={methodSlices(group)} valueLabel={t`${ph({ currency: currency.toUpperCase() })} settled`} />
        </div>
      ) : null}
    </section>
  ))}</div>;
}

function PaymentTable({ rows }: { rows: PaymentReportRow[] }) {
  return <div className="mt-4 min-w-0"><DataTable<PaymentReportRow & { id: number }> data={rows.map((row, id) => ({ ...row, id }))}
    columns={[
      { key: "currency", header: t`Currency`, className: STICKY_FIRST_COLUMN, render: row => row.currency.toUpperCase() },
      { key: "subject_type", header: t`Subject`, render: row => paymentSubjectLabel(row.subject_type) },
      { key: "status", header: t`Status`, render: row => <StatusPill label={paymentStatusLabel(row.status)}
        tone={row.status.startsWith("paid") ? "success" : row.status === "pending" ? "warn" : "neutral"} /> },
      { key: "settlement_method", header: t`Method`, render: row => row.settlement_method ? settlementMethodLabel(row.settlement_method) : "—" },
      { key: "payment_count", header: t`Payments`, className: "tabular-nums md:text-right" },
      ...([ ["amount_total", t`Total`], ["outstanding_amount", t`Outstanding`], ["refunded_amount", t`Refunded`] ] as const).map(([key, header]) => ({
        key, header, className: "tabular-nums md:text-right", render: (row: PaymentReportRow) => formatMoney(row[key], row.currency),
      })),
    ]} /></div>;
}

function methodSlices(rows: PaymentReportRow[]) {
  const totals = new Map<string, number>();
  for (const row of rows) {
    if (!row.settlement_method) continue;
    totals.set(row.settlement_method, (totals.get(row.settlement_method) ?? 0) + Number(row.amount_total));
  }
  return [...totals].map(([method, value]) => ({ label: settlementMethodLabel(method), value }));
}

function paymentGroups(rows: PaymentReportRow[]) {
  const groups = new Map<number, PaymentReportRow[]>();
  for (const row of rows) {
    if (row.makerspace_id === undefined) continue;
    groups.set(row.makerspace_id, [...(groups.get(row.makerspace_id) ?? []), row]);
  }
  return [...groups];
}

function currencyGroups(rows: PaymentReportRow[]) {
  const groups = new Map<string, PaymentReportRow[]>();
  for (const row of rows) groups.set(row.currency, [...(groups.get(row.currency) ?? []), row]);
  return [...groups];
}
