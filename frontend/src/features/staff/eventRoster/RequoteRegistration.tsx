import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../../lib/api";
import { eventErrorText } from "../eventUi";
import type { EventRegistration } from "../eventsApiTypes";
import { invalidateRegistrationViews } from "../eventsRegistrationApi";

type Quoted = EventRegistration & { quoted_currency?: string; quote_outdated?: boolean };

/** A price quoted before the space changed currency is never charged as the same number:
 * staff enter the price again and only then is a charge raised. */
export function RequoteRegistration({ row, makerspaceId, eventId }: { row: Quoted; makerspaceId: number; eventId: number }) {
  const client = useQueryClient();
  const [amount, setAmount] = useState("");
  const requote = useMutation({
    mutationFn: () => staffRequest<EventRegistration>(`/admin/event-registrations/${row.id}/requote/`,
      { method: "POST", body: JSON.stringify({ amount }) }),
    onSuccess: () => invalidateRegistrationViews(client, makerspaceId, eventId),
  });
  if (!row.quote_outdated) return null;
  const currency = String(row.quoted_currency ?? "").toUpperCase();
  return <form className="mt-1 grid gap-1" onSubmit={event => { event.preventDefault(); requote.mutate(); }}>
    <p className="text-xs text-warn-ink">{t({ id: "events.requote.notice",
      message: `The price was quoted in ${ph({ currency })}. Nothing is charged until you enter it again.` })}</p>
    <div className="flex flex-wrap items-center gap-2">
      <NumberTextInput money className="desk-input w-32" min="0" step="any" required value={amount}
        aria-label={t({ id: "events.requote.amount", message: `New price for ${ph({ name: row.name })}` })}
        onChange={text => setAmount(text)} />
      <button className="desk-button" type="submit" disabled={requote.isPending}>{t({ id: "events.requote.action", message: "Quote again" })}</button>
    </div>
    {requote.error ? <p className="text-xs text-danger" role="alert">{eventErrorText(requote.error)}</p> : null}
  </form>;
}
