import { ph, plural, t } from "@lingui/core/macro";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Field } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { downloadStaffFile, staffRequest } from "../../lib/api";
import { formatMoney } from "../staff/paymentsApi";
import { accountingKeys, financeError, journalPath, type JournalPreview } from "./financeApi";
import { localToday } from "./collectionSheetRows";

/**
 * Journal CSV for the space's bookkeeper (date, account, debit, credit, memo, reference, currency).
 * The preview is a read; the download is audited by the server. Account codes are the space's own
 * `account_codes` (Settings, Billing documents), so nothing here maps categories.
 */
export function AccountingExport({ makerspaceId, timeZone }: { makerspaceId: number; timeZone?: string }) {
  const today = localToday(undefined, timeZone);
  const [from, setFrom] = useState(`${today.slice(0, 8)}01`);
  const [to, setTo] = useState(today);
  const [currency, setCurrency] = useState("");
  const currencyOk = !currency.trim() || /^[a-zA-Z]{3}$/.test(currency.trim());
  const valid = Boolean(from && to && from <= to && currencyOk);
  const preview = useQuery({
    queryKey: accountingKeys.preview(makerspaceId, from, to, currency.trim().toLowerCase()),
    queryFn: () => staffRequest<JournalPreview>(journalPath(makerspaceId, from, to, currency, "preview")),
    enabled: valid, retry: false,
  });
  const download = useMutation({
    mutationFn: () => downloadStaffFile(journalPath(makerspaceId, from, to, currency, "csv"), `journal-${from}-${to}.csv`),
  });
  return <div className="grid min-w-0 gap-4">
    <p className="text-sm text-muted">{t`A balanced journal of what was collected, refunded, spent and paid out in the dates you choose, ready to import into your accounting package. Account codes come from your billing settings; any category you have not mapped uses a standard code. Downloads are recorded in the audit log.`}</p>
    <div className="grid gap-3 sm:grid-cols-3">
      <Field label={t`From`}><input type="date" className="desk-input" max={to || undefined} value={from} onChange={event => setFrom(event.target.value)} /></Field>
      <Field label={t`To`} error={from && to && from > to ? t`The end date is before the start date.` : undefined}>
        <input type="date" className="desk-input" min={from || undefined} value={to} onChange={event => setTo(event.target.value)} /></Field>
      <Field label={t`Currency (optional)`} error={currencyOk ? undefined : t`Use a three-letter code such as INR.`}>
        <input className="desk-input uppercase" maxLength={3} placeholder={t`All`} value={currency} onChange={event => setCurrency(event.target.value)} /></Field>
    </div>
    {preview.isLoading ? <LogoLoader label={t`Building the journal…`} size={48} className="min-h-16 py-3" /> : null}
    {preview.error ? <p role="alert" className="text-sm text-danger">{financeError(preview.error)}</p> : null}
    {preview.data ? <div className="grid gap-2 rounded-lg border border-line bg-panel p-3">
      <p className="text-sm">{preview.data.line_count ? plural(ph({ lineCount: preview.data.line_count }), { one: "# journal line.", other: "# journal lines." }) : t`Nothing was recorded in these dates.`}</p>
      <ul className="grid gap-1 text-sm tabular-nums">
        {Object.entries(preview.data.totals).map(([code, sum]) => <li key={code}>
          {t`${code}: debits ${ph({ debits: formatMoney(sum.debit, code.toLowerCase()) })}, credits ${ph({ credits: formatMoney(sum.credit, code.toLowerCase()) })}`}</li>)}
      </ul>
    </div> : null}
    {download.error ? <p role="alert" className="text-sm text-danger">{t`The download failed. Try again.`}</p> : null}
    <div><button type="button" className="desk-button-primary" disabled={!valid || download.isPending || !preview.data?.line_count}
      onClick={() => download.mutate()}>{t`Download CSV`}</button></div>
  </div>;
}
