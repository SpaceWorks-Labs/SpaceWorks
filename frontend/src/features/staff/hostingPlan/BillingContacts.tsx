import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { ErrorText } from "../../../components/ui/ErrorText";
import type { HostingInvoice } from "../platformSpaces/plansApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";

export function BillingContacts({ makerspaceId, invoice }: { makerspaceId: number; invoice: HostingInvoice }) {
  const [selected, setSelected] = useState(invoice.billing_contact_ids ?? []);
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: () => staffRequest(`/admin/makerspace/${makerspaceId}/hosting-invoices`, {
      method: "PATCH", body: JSON.stringify({ invoice_id: invoice.id, billing_contact_ids: selected }),
    }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["space-hosting-invoices", makerspaceId] }),
  });
  if (!invoice.billing_contact_options) return null;
  return <form aria-label={t`Billing contacts for ${ph({ invoiceNumber: invoice.number })}`} className="grid gap-2" onSubmit={event => {
    event.preventDefault(); save.mutate();
  }}>
    <p className="text-sm text-muted">{t`Space Managers receive hosting notices. You can also choose current finance contacts. Saving requires recent sign-in confirmation.`}</p>
    {invoice.billing_contact_options.map(person => <label key={person.id} className="flex min-h-11 items-center gap-2 text-sm">
      <input type="checkbox" checked={selected.includes(person.id)} disabled={save.isPending || selected.length >= 50 && !selected.includes(person.id)} onChange={event => setSelected(current =>
        event.target.checked ? [...current, person.id] : current.filter(id => id !== person.id))} />{person.name}
    </label>)}
    {save.error ? <ErrorText message={save.error.message} /> : null}
    {save.isSuccess ? <LiveStatus>{t`Saved.`}</LiveStatus> : null}
    <button className="desk-button w-fit" type="submit" disabled={save.isPending}>{save.isPending ? t`Saving…` : t`Save billing contacts`}</button>
  </form>;
}
