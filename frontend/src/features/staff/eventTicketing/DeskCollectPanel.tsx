import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ActionControl } from "../../../components/ui";
import { useQrImage } from "../eventBadges/BadgeCanvas";
import { useMutation } from "@tanstack/react-query";
import { ScreenHelp } from "../../help/HelpLink";
import { collectAtDesk, guestPayLink } from "./staffTicketingApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";

const methods = () => [["cash", t`Cash`], ["upi", t`UPI`], ["bank_transfer", t`Bank transfer`], ["card_machine", t`Card machine`], ["cheque", t`Cheque`], ["other", t`Other`]] as const;

/** G33: take a pending ticket payment at the check-in desk -- a receipt, or a pay-now link for the
 * attendee's phone -- and send the pay link for a guest just added. Money goes through the ledger. */
export function DeskCollectPanel({ registrationId, onCollected }: { registrationId: number; onCollected?: () => void }) {
  const [method, setMethod] = useState("cash");
  const [reference, setReference] = useState("");
  const collect = useMutation({ mutationFn: (terminal: boolean) => collectAtDesk(registrationId, { terminal, method: terminal ? undefined : method, reference }),
    onSuccess: () => onCollected?.() });
  const link = useMutation({ mutationFn: (send: boolean) => guestPayLink(registrationId, send) });
  const error = collect.error ?? link.error;
  const url = collect.data?.checkout_url || link.data?.pay_link;
  const qr = useQrImage(url ?? null);
  const recorded = Boolean(collect.data && !collect.data.checkout_url);
  const methodName = methods().find(([value]) => value === method)?.[1] ?? method;
  return <section className="grid gap-3 rounded-xl border border-line p-3" aria-label={t`Collect payment`}>
    <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-sm font-semibold text-ink">{t`This ticket is not paid yet`}</p>
      <ScreenHelp screen="events.desk-collect" className="" /></div>
    <div className="flex flex-wrap items-end gap-2">
      <label className="grid gap-1 text-sm">{t`Received as`}<select className="desk-input" value={method} onChange={event => setMethod(event.target.value)}>
        {methods().map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      <label className="grid gap-1 text-sm">{t`Reference`}<input className="desk-input" maxLength={64} value={reference} onChange={event => setReference(event.target.value)} /></label>
      <ActionControl primary action={{ label: t`Record payment`, disabled: collect.isPending || recorded, onClick: () => collect.mutate(false),
        confirm: { title: t`Record this payment?`, message: t`This ticket is marked paid (${ph({ method: methodName })}) and a receipt goes into the ledger. Take the money first.` } }} />
      <button type="button" className="desk-button" disabled={collect.isPending || recorded} onClick={() => collect.mutate(true)}>{t`Pay on phone`}</button>
      <button type="button" className="desk-button" disabled={link.isPending || recorded} onClick={() => link.mutate(true)}>{t`Email pay link`}</button>
    </div>
    {recorded ? <LiveStatus className="text-sm text-success-ink">{t`Payment recorded.`}</LiveStatus> : null}
    {link.data?.sent ? <LiveStatus className="text-sm text-muted">{t`Pay link emailed.`}</LiveStatus> : null}
    {url && !recorded && qr ? <figure className="grid justify-items-start gap-2 text-sm"><img src={qr} alt={t`QR code of the payment page`} className="h-44 w-44 border border-line bg-white p-3" style={{ imageRendering: "pixelated" }} />
      <figcaption>{t`The attendee scans this with their phone to pay.`}</figcaption></figure> : null}
    {url && !recorded ? <p className="break-all text-sm"><a className="underline" href={url} target="_blank" rel="noreferrer">{url}</a></p> : null}
    {error ? <p role="alert" className="text-sm text-danger">{error.message}</p> : null}
  </section>;
}
