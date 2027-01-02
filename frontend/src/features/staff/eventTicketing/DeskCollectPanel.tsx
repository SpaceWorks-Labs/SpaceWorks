import { plural, ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ActionControl } from "../../../components/ui";
import { useQrImage } from "../eventBadges/BadgeCanvas";
import { useMutation, useQuery } from "@tanstack/react-query";
import { formatMoney } from "../../../lib/money";
import { ScreenHelp } from "../../help/HelpLink";
import { collectAtDesk, deskCharge, guestPayLink } from "./staffTicketingApi";
import { mailFailureReason } from "../shop/receiptDelivery";
import { LiveStatus } from "../../../components/ui/LiveStatus";

const methods = () => [["cash", t`Cash`], ["upi", t`UPI`], ["bank_transfer", t`Bank transfer`], ["card_machine", t`Card machine`], ["cheque", t`Cheque`], ["other", t`Other`]] as const;

/** What really happened to the pay link mail; "sent" only when it was handed over. */
function mailed(result: { sent: boolean; reason?: string; sent_at?: string }) {
  if (result.sent) return t`Pay link emailed.`;
  if (result.reason === "already_sent") {
    const sentTime = result.sent_at ? new Date(result.sent_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
    return t`The pay link was already emailed at ${ph({ sentTime })}. If it has not arrived, send it again in a few minutes.`;
  }
  const reason = result.reason === "no_address" ? t`This account has no email address.` : mailFailureReason(result.reason ?? "failed");
  return t`The pay link was not emailed: ${ph({ reason })}`;
}

/** G33: take a pending ticket payment at the check-in desk -- a receipt, or a pay-now link for the
 * attendee's phone -- and send the pay link for a guest just added. Money goes through the ledger. */
export function DeskCollectPanel({ registrationId, onCollected }: { registrationId: number; onCollected?: () => void }) {
  const [method, setMethod] = useState("cash");
  const [reference, setReference] = useState("");
  const collect = useMutation({ mutationFn: (terminal: boolean) => collectAtDesk(registrationId, { terminal, method: terminal ? undefined : method, reference }),
    onSuccess: () => onCollected?.() });
  const link = useMutation({ mutationFn: (send: boolean) => guestPayLink(registrationId, send) });
  // Decision 2254: a group order is one charge, so the desk sees seats and total before taking money.
  const charge = useQuery({ queryKey: ["desk-charge", registrationId], queryFn: () => deskCharge(registrationId), retry: false, gcTime: 0, staleTime: 0 });
  const due = charge.data && t({ id: "events.desk.due", message: `${plural(ph({ seatCount: charge.data.seats }), { one: "# seat", other: "# seats" })}, ${ph({ total: formatMoney(charge.data.amount, charge.data.currency) })} in total` });
  const error = collect.error ?? link.error ?? charge.error;
  const url = collect.data?.checkout_url || link.data?.pay_link;
  const qr = useQrImage(url ?? null);
  const recorded = Boolean(collect.data && !collect.data.checkout_url);
  const methodName = methods().find(([value]) => value === method)?.[1] ?? method;
  return <section className="grid gap-3 rounded-xl border border-line p-3" aria-label={t`Collect payment`}>
    <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-sm font-semibold text-ink">{t`This ticket is not paid yet`}</p>
      <ScreenHelp screen="events.desk-collect" className="" /></div>
    {due ? <p className="text-sm tabular-nums text-ink">{due}</p> : null}
    <div className="flex flex-wrap items-end gap-2">
      <label className="grid gap-1 text-sm">{t`Received as`}<select className="desk-input" value={method} onChange={event => setMethod(event.target.value)}>
        {methods().map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label className="grid gap-1 text-sm">{t`Reference`}<input className="desk-input" maxLength={64} value={reference} onChange={event => setReference(event.target.value)} /></label>
      <ActionControl primary action={{ label: t`Record payment`, disabled: !due || collect.isPending || recorded, onClick: () => collect.mutate(false),
        confirm: { title: t`Record this payment?`, message: t({ id: "events.desk.confirmRecord", message: `${ph({ due: due ?? "" })}. It is marked paid (${ph({ method: methodName })}) and a receipt goes into the ledger. Take the money first.` }) } }} />
      <ActionControl action={{ label: t`Pay on phone`, disabled: !due || collect.isPending || recorded, onClick: () => collect.mutate(true),
        confirm: { title: t({ id: "events.desk.phoneTitle", message: "Open a payment page?" }), message: t({ id: "events.desk.confirmPhone", message: `${ph({ due: due ?? "" })}. The attendee pays this on their phone.` }) } }} />
      <button type="button" className="desk-button" disabled={link.isPending || recorded} onClick={() => link.mutate(true)}>{t`Email pay link`}</button>
    </div>
    {recorded ? <LiveStatus className="text-sm text-success-ink">{t`Payment recorded.`}</LiveStatus> : null}
    {link.variables && link.data ? <LiveStatus className={link.data.sent ? "text-sm text-muted" : "text-sm text-danger"}>{mailed(link.data)}</LiveStatus> : null}
    {url && !recorded && qr ? <figure className="grid justify-items-start gap-2 text-sm"><img src={qr} alt={t`QR code of the payment page`} className="h-44 w-44 border border-line bg-white p-3" style={{ imageRendering: "pixelated" }} />
      <figcaption>{t`The attendee scans this with their phone to pay.`}</figcaption></figure> : null}
    {url && !recorded ? <p className="break-all text-sm"><a className="underline" href={url} target="_blank" rel="noreferrer">{url}</a></p> : null}
    {error ? <p role="alert" className="text-sm text-danger">{error.message}</p> : null}
  </section>;
}
