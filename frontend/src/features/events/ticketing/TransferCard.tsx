import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { BoxArt } from "../../../components/BoxSpinner";
import { Card, ErrorText, Field } from "../../../components/ui";
import { StructuredApiError } from "../../../lib/api";
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { formatEventDateTime } from "../formatEventDateTime";
import { cancelTransfer, transferTicket, type OpenTransferOffer } from "./ticketingMemberApi";

function errorMessage(error: unknown) {
  if (error instanceof StructuredApiError) return error.detail ?? error.message;
  return error instanceof Error ? error.message : t`Something went wrong. Try again.`;
}

type Props = {
  makerspaceId: number; registrationId: number; timeZone?: string;
  /** The offer still waiting for an answer, from the ticket, so it is here after a reload too. */
  offer: OpenTransferOffer | null;
  /** False when only taking the offer back is left (for example after the transfer deadline). */
  canOffer: boolean;
};

/** Pass my ticket on: offer it, see who it was offered to, take the offer back or offer it to someone else (screens-05-r2 F3). */
export function TransferCard({ makerspaceId, registrationId, timeZone, offer, canOffer }: Props) {
  const client = useQueryClient();
  const [email, setEmail] = useState("");
  const [replacing, setReplacing] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const sending = useRef(false);
  // line-web-02-r3 F1: one key per address, reused on retry, so a lost response never makes a second offer.
  const attempt = useRef<{ email: string; key: string } | null>(null);
  const refresh = (next: OpenTransferOffer | null) => {
    // The ticket is the one source of the open offer: show the answer now, then let the server confirm it.
    client.setQueriesData<{ registration_id?: number }>({ queryKey: ["event-ticket", makerspaceId] },
      old => old?.registration_id === registrationId ? { ...old, transfer_offer: next } : old);
    void client.invalidateQueries({ queryKey: ["event-ticket", makerspaceId] });
  };
  const transfer = useMutation({ mutationFn: () => {
      const address = email.trim();
      if (attempt.current?.email !== address) attempt.current = { email: address, key: crypto.randomUUID() };
      return transferTicket(makerspaceId, registrationId, address, attempt.current.key);
    },
    onSuccess: result => { setReplacing(false); cancel.reset(); refresh({ to_email: email.trim(), expires_at: result.expires_at }); },
    onError: () => { sending.current = false; } });
  const startOver = () => { sending.current = false; attempt.current = null; setEmail(""); transfer.reset(); };
  const cancel = useMutation({ mutationFn: () => cancelTransfer(makerspaceId, registrationId),
    onSuccess: () => { startOver(); refresh(null); heading.current?.focus(); },
    // Refused as not found: the ticket went to the other person meanwhile. Ask the server for the present state.
    onError: () => { void client.invalidateQueries({ queryKey: ["event-ticket", makerspaceId] }); } });
  // The offer this card sent can end elsewhere (another tab, a cancelled place): then a new one can be sent (screens-05-r3 F4).
  const shown = useRef(offer);
  useEffect(() => {
    const ended = Boolean(shown.current) && !offer;
    shown.current = offer;
    if (ended && transfer.isSuccess) startOver();
  });
  const showForm = canOffer && (!offer || replacing);
  useUnsavedWork(showForm && !transfer.isSuccess && email.trim() !== "");
  const sent = transfer.data;
  const news = cancel.isSuccess ? t`The offer is cancelled. The ticket stays yours, and the emailed link no longer works.` : "";
  return <Card><form className="grid gap-3" onSubmit={e => {
    e.preventDefault();
    if (sending.current || !showForm || !email.trim()) return;
    sending.current = true;
    transfer.mutate();
  }}>
    <h2 className="title-section" ref={heading} tabIndex={-1}>{t`Transfer this ticket`}</h2>
    {offer ? <p className="min-w-0 break-words text-sm text-ink">{t`Offered to ${ph({ email: offer.to_email })}. The offer ends on ${ph({ dateTime: formatEventDateTime(offer.expires_at, timeZone) })}. The ticket is yours until they accept.`}</p> : null}
    {showForm ? <>
      <p className="text-sm text-muted">{t`We email the person a link. Your place becomes theirs only when they accept it while signed in with that address. The offer expires if they do not accept in time.`}</p>
      {offer ? <p className="text-sm text-muted">{t`When you send this offer, the earlier one stops working.`}</p> : null}
      <Field label={t`Their email address`}><input className="desk-input" type="email" required value={email} disabled={transfer.isPending || transfer.isSuccess}
        onChange={e => setEmail(e.target.value)} autoComplete="email" /></Field>
    </> : null}
    {transfer.error ? <ErrorText message={errorMessage(transfer.error)} /> : null}
    {cancel.error ? <ErrorText message={cancel.error instanceof StructuredApiError && cancel.error.status === 404
      ? t`This ticket is not yours any more. The person may have accepted it already.` : errorMessage(cancel.error)} /> : null}
    <p role="status" className={sent || news ? "text-sm text-ink" : "sr-only"}>{sent
      ? <time dateTime={sent.expires_at}>{t`Offer sent. It expires ${ph({ dateTime: formatEventDateTime(sent.expires_at, timeZone) })}.`}</time> : news}</p>
    <div className="flex flex-wrap gap-2">
      {showForm ? <button type="submit" className="desk-button" disabled={transfer.isPending || transfer.isSuccess || !email.trim()}>
        {transfer.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Send the transfer offer`}</button> : null}
      {offer && canOffer ? <button type="button" className="desk-button" disabled={transfer.isPending || cancel.isPending} onClick={() => {
        startOver(); cancel.reset(); setReplacing(!replacing);
      }}>{replacing ? t`Keep the current offer` : t`Send to a different address`}</button> : null}
      {offer && !replacing ? <button type="button" className="desk-button" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
        {cancel.isPending ? <><BoxArt size={16} mono />{t`Cancelling…`}</> : t`Cancel the offer`}</button> : null}
    </div>
  </form></Card>;
}
