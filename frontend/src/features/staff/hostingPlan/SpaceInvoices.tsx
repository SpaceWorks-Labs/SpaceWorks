import { useState } from "react";
import { ph, t } from "@lingui/core/macro";
import { EmptyState, ErrorText, ListRow } from "../../../components/ui";
import { authErrorMessage } from "../../../lib/api/authErrorCopy";
import { InvoiceStatus } from "../platformSpaces/InvoiceStatus";
import { StructuredApiError } from "../../../lib/api/errors";
import { formatMoney } from "../platformSpaces/plansApi";
import { paymentMethodLabel } from "../../../lib/money";
import { useInvoiceCheckout, useSpaceInvoices } from "./spacePlanApi";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { BillingContacts } from "./BillingContacts";
import { PagePager } from "../../../components/ui/PagePager";
import { useStepBackPage } from "../../../lib/useStepBackPage";

/** The space's hosting invoices; an open one can be paid online when the platform takes online payments. */
export function SpaceInvoices({ makerspaceId }: { makerspaceId: number }) {
  const [page, setPage] = useState(1);
  const invoices = useSpaceInvoices(makerspaceId, page);
  useStepBackPage(invoices, page, setPage);
  const checkout = useInvoiceCheckout(makerspaceId);
  if (invoices.isLoading) return <LogoLoader size={48} className="min-h-24 py-3" />;
  if (invoices.isError) return <ErrorText resource={t`invoices`} onRetry={isRetryable(invoices.error) ? () => { void invoices.refetch(); } : undefined} />;
  const rows = invoices.data?.results ?? [];
  if (!rows.length) return <EmptyState message={t`No hosting invoices yet.`} />;
  return <div className="grid gap-3">
    {checkout.error ? <p role="alert" className="text-sm text-danger">{checkout.error instanceof StructuredApiError && checkout.error.code === "invoice_not_open"
      ? t`This invoice is no longer open. Refresh to see its current state.`
      : checkout.error instanceof StructuredApiError && checkout.error.code === "checkout_in_progress"
        ? t`A checkout for this invoice is already open or starting. Wait a moment, then try again.`
        : checkout.error instanceof StructuredApiError && checkout.error.code === "checkout_completing"
          ? t`A payment for this invoice just went through. It will show as paid shortly.` : authErrorMessage(checkout.error, t`Couldn't start the payment. Try again.`)}</p> : null}
    {rows.map(invoice => <div key={invoice.id} className="grid gap-2"><ListRow title={`${invoice.number} · ${formatMoney(invoice.amount_minor, invoice.currency)}`}
      meta={[t`Due ${ph({ dueOn: formatDate(`${invoice.due_on}T00:00:00`) })}`, invoice.description, invoice.receipts.length ? t`Paid by ${ph({ paymentMethodLabel: paymentMethodLabel(invoice.receipts[0].method) })}` : ""].filter(Boolean).join(" · ")}
      right={<div className="flex flex-wrap items-center gap-2"><InvoiceStatus invoice={invoice} />
        {invoice.status === "open" && invoice.online_payable ? <button type="button" className="desk-button-primary"
          disabled={checkout.isPending} onClick={() => checkout.mutate(invoice.id)}>{checkout.isPending && checkout.variables === invoice.id ? t`Opening…` : t`Pay online`}{" "}<span className="sr-only">{invoice.number}</span></button> : null}
      </div>} />
      <BillingContacts makerspaceId={makerspaceId} invoice={invoice} />
    </div>)}
    <PagePager page={page} setPage={setPage} count={invoices.data?.count} disabled={invoices.isFetching} />
  </div>;
}
