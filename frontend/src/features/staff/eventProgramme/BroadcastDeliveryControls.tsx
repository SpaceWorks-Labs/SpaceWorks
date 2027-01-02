import { ph, plural, t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { ConfirmDialog } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { EventTimeInput } from "../../events/EventTimeInput";
import { eventErrorText } from "../eventUi";
import { useBroadcastCommand, type BroadcastCampaign, type BroadcastPreview } from "./broadcastApi";
import { isProtectedDenial } from "./sessionScope";
import { BroadcastTalliesRow } from "./BroadcastTalliesRow";
import { BroadcastUndoBar } from "./BroadcastUndoBar";
import { LiveStatus } from "../../../components/ui/LiveStatus";

export function BroadcastDeliveryControls({ makerspaceId, eventId, campaign }: { makerspaceId: number; eventId: number; campaign: BroadcastCampaign }) {
  const [mode, setMode] = useState<"desktop" | "mobile">("desktop");
  const [confirmed, setConfirmed] = useState(false);
  const [sendAt, setSendAt] = useState<string | null>(() => new Date(Math.ceil((Date.now() + 120000) / 60000) * 60000).toISOString());
  const [cancelling, setCancelling] = useState(false);
  const ids = useRef(new Map<string, string>());
  const preview = useBroadcastCommand<BroadcastPreview>(makerspaceId, eventId, campaign.id, "preview");
  const test = useBroadcastCommand<{ state: string }>(makerspaceId, eventId, campaign.id, "test");
  const schedule = useBroadcastCommand<BroadcastCampaign>(makerspaceId, eventId, campaign.id, "schedule", () => toast(t`Broadcast scheduled.`));
  const cancel = useBroadcastCommand<BroadcastCampaign>(makerspaceId, eventId, campaign.id, "cancel", () => toast(t`Broadcast cancelled. Nothing further will be sent.`));
  const send = useBroadcastCommand<BroadcastCampaign>(makerspaceId, eventId, campaign.id, "send");
  const latest = cancel.data ?? send.data ?? campaign;
  const holding = latest.undo_hold && latest.status === "scheduled" && !!latest.available_at;
  const command = (action: string, body = {}, version = campaign.version) => {
    const digest = JSON.stringify([campaign.id, version, action, body]);
    if (!ids.current.has(digest)) ids.current.set(digest, crypto.randomUUID());
    return { ...body, operation_id: ids.current.get(digest)!, expected_version: version };
  };
  const result = preview.data;
  const error = preview.error || test.error || schedule.error || send.error || cancel.error;
  if (isProtectedDenial(error)) return <p role="alert" className="text-sm text-danger">{t`This broadcast is no longer available for your access.`}</p>;
  return <div className="grid gap-3">
    <div className="flex flex-wrap gap-2">{campaign.render_schema_version === 2 && campaign.status === "draft" ? <button className="desk-button" type="button" disabled={preview.isPending} onClick={() => { setConfirmed(false); preview.mutate(command("preview")); }}>{t`Preview audience and message`}</button> : null}
      {["draft", "scheduled", "queued", "sending"].includes(latest.status) && !holding ? <button className="desk-button-danger-outline" type="button" disabled={cancel.isPending} onClick={() => setCancelling(true)}>{t`Cancel broadcast`}</button> : null}</div>
    <ConfirmDialog open={cancelling} tone="danger" title={t`Cancel this broadcast?`} confirmLabel={t`Cancel broadcast`} cancelLabel={t`Keep it`}
      message={t`Nobody who has not received it yet will get it. This cannot be undone, but the message can be reused.`} onCancel={() => setCancelling(false)}
      onConfirm={() => { setCancelling(false); cancel.mutate(campaign.render_schema_version === 2 ? command("cancel", {}, latest.version) : {}); }} />
    {holding ? <BroadcastUndoBar until={latest.available_at!} busy={cancel.isPending} onUndo={() => cancel.mutate(command("cancel", {}, latest.version))} /> : null}
    {campaign.render_schema_version !== 2 || campaign.status !== "draft" ? <div className="grid gap-2"><p className="whitespace-pre-wrap rounded-xl border border-line bg-surface p-3 text-sm">{campaign.body}</p><p className="text-xs text-muted">{t`Reuse this message to create a new draft with a current audience preview.`}</p></div> : null}
    {result ? <div className="grid gap-3 rounded-xl border border-line bg-surface p-3">
      <p className="text-sm font-semibold">{plural(ph({ recipientCount: result.recipient_count }), { one: "# eligible recipient at this revision", other: "# eligible recipients at this revision" })}</p>
      <div className="flex gap-2"><button type="button" className="desk-button" aria-pressed={mode === "desktop"} onClick={() => setMode("desktop")}>{t`Desktop`}</button><button type="button" className="desk-button" aria-pressed={mode === "mobile"} onClick={() => setMode("mobile")}>{t`Mobile`}</button></div>
      <iframe sandbox="allow-same-origin" title={mode === "desktop" ? t`Desktop message preview` : t`Mobile message preview`} srcDoc={mode === "desktop" ? result.desktop_html : result.mobile_html} className={`h-96 w-full rounded-xl border border-line bg-white ${mode === "mobile" ? "max-w-[375px]" : ""}`} />
      <details><summary className="min-h-11 cursor-pointer text-sm">{t`Plain-text preview`}</summary><p className="whitespace-pre-wrap text-sm">{result.text}</p></details>
      <button type="button" className="desk-button justify-self-start" disabled={test.isPending} onClick={() => test.mutate(command("test", { preview_id: result.preview_id }))}>{t`Send test to myself`}</button>
      {test.isSuccess ? <LiveStatus className="text-sm">{test.data.state === "queued" ? t`Test queued for your own verified address.` : test.data.state === "skipped" ? t`Test was skipped by your delivery preferences or address eligibility.` : t`The test could not be queued. Check delivery settings.`}</LiveStatus> : null}
      {campaign.status === "draft" ? <><EventTimeInput label={t`Send at`} value={sendAt} onChange={setSendAt} />
        <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />{plural(ph({ recipientCount: result.recipient_count }), { one: "I confirm this message and # recipient", other: "I confirm this message and # recipients" })}</label>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="desk-button" disabled={!confirmed || !sendAt || new Date(sendAt).getTime() < Date.now() + 10000 || schedule.isPending || send.isPending} onClick={() => schedule.mutate(command("schedule", { preview_id: result.preview_id, revision: result.revision, recipient_count: result.recipient_count, confirm: true, available_at: new Date(sendAt!).toISOString() }))}>{t`Schedule broadcast`}</button>
          <button type="button" className="desk-button-primary" disabled={!confirmed || send.isPending || schedule.isPending || !!send.data} onClick={() => send.mutate(command("send", { preview_id: result.preview_id, revision: result.revision, recipient_count: result.recipient_count, confirm: true }))}>{t`Send now`}</button>
        </div>
        <p className="text-xs text-muted">{t`Send now waits five seconds so you can undo. A scheduled send must be at least five seconds away. The server rechecks the audience, sender access and quiet hours before delivery.`}</p></> : null}
    </div> : null}
    {error ? <p role="alert" className="text-sm text-danger">{eventErrorText(error)}</p> : null}
    {campaign.render_schema_version === 2 ? <BroadcastTalliesRow makerspaceId={makerspaceId} eventId={eventId} campaignId={campaign.id} status={latest.status} /> : null}
  </div>;
}
