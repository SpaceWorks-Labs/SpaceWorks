import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { toast } from "../../../components/ui/toastStore";
import { ActionDialog } from "./ActionDialog";
import { formatMoney, useInvoiceAction, type HostingExtraPayment, type HostingInvoice } from "./plansApi";

/** Money that arrived for an invoice already paid or voided. It is sent back only when asked here. */
export function InvoiceExtraPayments({ invoice }: { invoice: HostingInvoice }) {
  const [chosen, setChosen] = useState<HostingExtraPayment | null>(null);
  const action = useInvoiceAction();
  if (!invoice.extra_payments?.length) return null;
  const amountOf = (payment: HostingExtraPayment) => formatMoney(payment.amount_minor ?? invoice.amount_minor, payment.currency);
  return <div className="grid gap-2">
    {invoice.extra_payments.map(payment => <div key={payment.reference} className="flex flex-wrap items-center gap-2">
      <p className="text-sm">{invoice.status === "void"
        ? t`Paid after it was voided: ${ph({ amount: amountOf(payment) })} (${ph({ reference: payment.reference })}).`
        : t`Paid twice: ${ph({ amount: amountOf(payment) })} arrived again (${ph({ reference: payment.reference })}).`}</p>
      {payment.refunded ? <span className="text-sm">{t`Refunded`}</span>
        : payment.pending ? <span className="text-sm">{t`Refund sent. The result is not known yet.`}</span>
        : payment.partial ? <span className="text-sm">{t`${ph({ returned: formatMoney(payment.returned_minor ?? 0, payment.currency) })} of this payment was refunded at the provider. Refund the rest there.`}</span>
        : <>{payment.unreadable ? <span className="text-sm">{t`The provider could not be asked about this refund. Check the payment at the provider.`}</span>
          : payment.unconfirmed ? <span className="text-sm">{t`The provider shows no refund so far. It may still arrive: check the payment at the provider, or send the same request again.`}</span> : null}
          <button type="button" className="desk-button" aria-label={t`Refund payment ${ph({ reference: payment.reference })}`}
            onClick={() => { action.reset(); setChosen(payment); }}>{t`Refund…`}</button></>}
    </div>)}
    {chosen ? <ActionDialog title={t`Refund the extra payment`} confirmLabel={t`Refund`} tone="danger" pending={action.isPending} error={action.error}
      message={t`${ph({ amount: amountOf(chosen) })} is sent back to ${ph({ makerspaceName: invoice.makerspace_name })} through the payment provider. This cannot be undone.`}
      onCancel={() => setChosen(null)}
      onSubmit={() => action.mutate({ path: `${invoice.id}/refund-extra-payment`, body: { reference: chosen.reference } },
        { onSuccess: () => { toast(t`Refund sent.`); setChosen(null); } })} /> : null}
  </div>;
}
