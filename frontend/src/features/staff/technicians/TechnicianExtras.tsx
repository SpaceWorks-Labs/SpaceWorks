import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ConfirmDialog } from "../../../components/ui";
import { CHANNEL_LABELS, useArchiveTechnician, useOptInLink, useWithdrawConsent, type Channel, type OptInLink, type Technician } from "./techniciansApi";

/** What can be done to a saved technician besides changing the record: the opt-in link, stopping a channel, archiving. */
export function TechnicianExtras({ technician, onArchived }: { technician: Technician; onArchived: () => void }) {
  const link = useOptInLink();
  const withdraw = useWithdrawConsent();
  const archive = useArchiveTechnician();
  const [sent, setSent] = useState<OptInLink | null>(null);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [confirmWithdraw, setConfirmWithdraw] = useState<Exclude<Channel, "email"> | null>(null);
  return <div className="grid gap-2 rounded-xl border border-line p-3 text-sm">
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button-ghost" disabled={link.isPending}
        onClick={() => link.mutate(technician.id, { onSuccess: setSent })}>{t`Send chat opt-in link`}</button>
      {(["telegram", "whatsapp", "sms"] as const).filter(channel => technician.consent[channel]).map(channel =>
        <button key={channel} type="button" className="desk-button-ghost" disabled={withdraw.isPending} onClick={() => { withdraw.reset(); setConfirmWithdraw(channel); }}>
          {t`Stop ${ph({ channelLabel: CHANNEL_LABELS()[channel] })}`}</button>)}
      {confirmWithdraw ? <ConfirmDialog open title={t`Stop ${ph({ channelLabel: CHANNEL_LABELS()[confirmWithdraw] })} notifications?`}
        message={t`The technician will need to opt in again to receive these notifications.`}
        confirmLabel={t`Stop notifications`} pending={withdraw.isPending} error={withdraw.error}
        onCancel={() => setConfirmWithdraw(null)} onConfirm={() => withdraw.mutate(
          { id: technician.id, channel: confirmWithdraw }, { onSuccess: () => setConfirmWithdraw(null) },
        )} /> : null}
      {!technician.is_archived ? <button type="button" className="desk-button-danger" disabled={archive.isPending}
        onClick={() => setConfirmArchive(true)}>{t`Archive`}</button> : null}
      <ConfirmDialog open={confirmArchive} tone="danger" title={t`Archive ${ph({ technicianName: technician.name })}?`} confirmLabel={t`Archive`} pending={archive.isPending} error={archive.error}
        message={t`They can no longer be assigned repairs or maintenance. Their past work stays on the record.`}
        onCancel={() => setConfirmArchive(false)} onConfirm={() => archive.mutate(technician.id, { onSuccess: () => { setConfirmArchive(false); onArchived(); } })} />
    </div>
    {sent ? <p className="break-words">{sent.emailed ? t`Emailed. ` : ""}{t`Link: `}<span className="code-text">{sent.url}</span>.
      {t`For Telegram they send`} <span className="code-text">{sent.telegram_start}</span> {t`to your space's bot.`}</p> : null}
    {link.error || withdraw.error || archive.error ? <p role="alert" className="text-danger">
      {(link.error ?? withdraw.error ?? archive.error)?.message}</p> : null}
  </div>;
}
