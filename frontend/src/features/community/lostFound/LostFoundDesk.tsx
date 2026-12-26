import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { LogoLoader } from "../../../components/LogoLoader";
import { ConfirmDialog, EmptyState, ErrorText, Field, PagePager, StatusPill } from "../../../components/ui";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { guestErrorText } from "../../guestPasses/api";
import { foundText } from "./foundText";
import { lostFoundKeys, lostFoundStaffApi, type LostFoundStatus, type StaffItem } from "./api";
import { anyFilled, useUnsavedWork } from "../../../lib/unsavedWork";

/** Who asked, with their note inside the same message (line-web-02-r2 F7, P1-F12). */
function claimText({ claim_requested_by_name: name, claim_note: note }: StaffItem) {
  return note ? t`${name} asked for this: ${note}` : t`${name} asked for this`;
}

/** Disposing cannot be undone, so a waiting claim is named first (screens-07 F8). */
function disposeText({ claim_requested_by_name: name, claim_pending }: StaffItem) {
  if (name) return t`${name} has asked for this item and is still waiting for an answer. Disposing of it closes it for good. You cannot undo this here.`;
  return claim_pending ? t`Someone has asked for this item and is still waiting for an answer. Disposing of it closes it for good. You cannot undo this here.`
    : t`This closes the found item as disposed of. You cannot undo this here.`;
}

type Resolution = { action: "handOver" | "decline" | "dispose"; item: StaffItem };

const statusLabel = (status: LostFoundStatus) => ({ found: t`Waiting`, claimed: t`Handed over`, disposed: t`Disposed of` })[status];

/** Members › Lost and found (decision 980): log items, see who asked for them, hand over or dispose. */
export function LostFoundDesk({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [status, setStatus] = useState<string>("found");
  const [page, setPage] = useState(1);
  const [form, setForm] = useState({ description: "", found_location: "", details: "" });
  const [confirming, setConfirming] = useState<Resolution | null>(null);
  const [disposalNote, setDisposalNote] = useState("");
  useUnsavedWork(anyFilled(form) || Boolean(confirming) && disposalNote !== "");
  const [visitor, setVisitor] = useState<{ id: number; name: string } | null>(null);
  const list = useQuery({ queryKey: lostFoundKeys.staff(makerspaceId, status, page), queryFn: () => lostFoundStaffApi.list(makerspaceId, status, page) });
  const leaving = useStepBackPage(list, page, setPage);
  const refresh = () => client.invalidateQueries({ queryKey: lostFoundKeys.all(makerspaceId) });
  const log = useMutation({
    mutationFn: () => lostFoundStaffApi.log(makerspaceId, { description: form.description.trim(), found_location: form.found_location.trim(), details: form.details.trim() }),
    onSuccess: () => { setForm({ description: "", found_location: "", details: "" }); return refresh(); },
  });
  const handOver = useMutation({
    mutationFn: ({ item, name }: { item: StaffItem; name: string }) =>
      lostFoundStaffApi.handOver(makerspaceId, item.id, { claimed_by_name: name }),
    onSuccess: () => { setVisitor(null); return refresh(); },
  });
  const resolve = useMutation({
    mutationFn: ({ action, item }: Resolution) => {
      if (action === "dispose") return lostFoundStaffApi.dispose(makerspaceId, item.id, disposalNote.trim());
      if (action === "decline") return lostFoundStaffApi.declineClaim(makerspaceId, item.id);
      return lostFoundStaffApi.handOver(makerspaceId, item.id, {});
    },
    onSuccess: () => { setConfirming(null); return refresh(); },
  });
  const begin = (resolution: Resolution) => { resolve.reset(); setDisposalNote(""); setConfirming(resolution); };
  const rows = list.isError ? [] : list.data?.results ?? [];
  const logErrors = placeFieldErrors(log.error, ["description", "found_location", "details"], log.error ? guestErrorText(log.error) : "");
  const handoverErrors = placeFieldErrors(handOver.error, ["claimed_by_name"], handOver.error ? guestErrorText(handOver.error) : "");
  const resolutionLabel = { handOver: t`Hand over`, decline: t`Decline claim`, dispose: t`Dispose` };
  return <div className="grid gap-5">
    {list.isSuccess ? <form className="grid gap-3 rounded-2xl border border-line bg-panel p-4" aria-label={t`Log a found item`}
      onSubmit={(event) => { event.preventDefault(); if (form.description.trim() && !log.isPending) log.mutate(); }}>
      <Field label={t`What was found`} error={logErrors.on("description")} hint={t`Members see this. Keep it general, such as "Phone" or "Blue jacket".`}><input className="desk-input" maxLength={160} required value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t`Where`} error={logErrors.on("found_location")} optional hint={t`Members see this.`}><input className="desk-input" maxLength={120} value={form.found_location} onChange={(event) => setForm({ ...form, found_location: event.target.value })} /></Field>
        <Field label={t`Identifying details`} error={logErrors.on("details")} optional hint={t`Only staff see this. Write what the owner should be able to tell you.`}><input className="desk-input" maxLength={500} value={form.details} onChange={(event) => setForm({ ...form, details: event.target.value })} /></Field>
      </div>
      <div><button type="submit" className="desk-button-primary min-h-11" disabled={log.isPending || !form.description.trim()}>{log.isPending ? t`Saving…` : t`Log item`}</button></div>
      {logErrors.general ? <ErrorText message={logErrors.general}
        onRetry={log.error && isRetryable(log.error) && form.description.trim() ? () => log.mutate() : undefined} /> : null}
    </form> : null}
    <section aria-label={t`Lost and found items`} className="grid gap-3">
      <label className="grid gap-1 text-xs text-muted">{t`Show`}
        <select className="desk-input min-h-11 w-fit" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
          <option value="found">{statusLabel("found")}</option><option value="claimed">{statusLabel("claimed")}</option>
          <option value="disposed">{statusLabel("disposed")}</option><option value="">{t`All`}</option></select></label>
      {list.isLoading ? <LogoLoader label={t`Loading items…`} size={48} className="min-h-16 py-3" /> : null}
      {leaving ? null : <QueryErrors queries={[list]} />}
      {list.isSuccess && !rows.length ? <EmptyState message={t`Nothing here.`} /> : null}
      <ul className="grid gap-3">
        {rows.map((item) => <li key={item.id} className="grid gap-3 rounded-2xl border border-line bg-panel p-4">
          <div className="flex flex-wrap items-start gap-3">
            <div className="min-w-0 flex-1 basis-56">
              <p className="title-section break-words">{item.description}</p>
              <p className="text-sm text-muted">{foundText(item)}</p>
              {item.details ? <p className="text-sm text-ink [overflow-wrap:anywhere]">{t`Only staff see this: ${ph({ details: item.details })}`}</p> : null}
              {item.claim_requested_by_name ? <p className="text-sm text-ink">{claimText(item)}</p> : null}
              {item.status === "claimed" ? <p className="text-sm text-muted">{t`Handed to ${ph({ claimedByLabel: item.claimed_by_label })}`}</p> : null}
              {item.status === "disposed" && item.disposal_note ? <p className="text-sm text-muted">{item.disposal_note}</p> : null}
            </div>
            <StatusPill tone={item.status === "found" ? "warn" : "neutral"} label={statusLabel(item.status)} />
          </div>
          {item.status === "found" ? <div className="flex flex-wrap items-center gap-2">
            {item.claim_requested_by ? <button type="button" className="desk-button-primary min-h-11" disabled={resolve.isPending || handOver.isPending}
              aria-label={t`Hand over to ${ph({ claimRequestedByName: item.claim_requested_by_name })}: ${ph({ description: item.description })}`} onClick={() => begin({ action: "handOver", item })}>{t`Hand over to ${ph({ claimRequestedByName: item.claim_requested_by_name })}`}</button> : null}
            {item.claim_requested_by ? <button type="button" className="desk-button min-h-11" disabled={resolve.isPending || handOver.isPending}
              aria-label={t`Decline claim: ${ph({ description: item.description })}`} onClick={() => begin({ action: "decline", item })}>{t`Decline claim`}</button> : null}
            <button type="button" className="desk-button min-h-11" aria-label={t`Hand over to someone else: ${ph({ description: item.description })}`}
              disabled={resolve.isPending || handOver.isPending} onClick={() => { handOver.reset(); setVisitor({ id: item.id, name: "" }); }}>{t`Hand over to someone else`}</button>
            <button type="button" className="desk-button-ghost min-h-11" disabled={resolve.isPending || handOver.isPending}
              aria-label={t`Dispose of ${ph({ description: item.description })}`} onClick={() => begin({ action: "dispose", item })}>{t`Dispose`}</button>
          </div> : null}
          {visitor?.id === item.id && item.status === "found" ? <form className="flex flex-wrap items-end gap-2" aria-label={t`Collected by`}
            onSubmit={(event) => { event.preventDefault(); if (visitor.name.trim() && !handOver.isPending && !resolve.isPending) handOver.mutate({ item, name: visitor.name.trim() }); }}>
            <Field label={t`Collected by (name)`} error={handoverErrors.on("claimed_by_name")} className="min-w-48 flex-1"><input className="desk-input" maxLength={80} required value={visitor.name} onChange={(event) => setVisitor({ id: item.id, name: event.target.value })} /></Field>
            <button type="submit" className="desk-button-primary min-h-11" disabled={handOver.isPending || resolve.isPending || !visitor.name.trim()}>{t`Hand over`}</button>
            <button type="button" className="desk-button" disabled={handOver.isPending} onClick={() => { handOver.reset(); setVisitor(null); }}>{t`Cancel`}</button>
            <p className="basis-full text-sm text-muted">{t`This records who collected the item and closes it in lost and found.`}</p>
            {handoverErrors.general ? <ErrorText message={handoverErrors.general}
              onRetry={handOver.error && isRetryable(handOver.error) && handOver.variables ? () => handOver.mutate(handOver.variables!) : undefined} /> : null}
          </form> : null}
        </li>)}
      </ul>
      <PagePager page={page} setPage={setPage} count={list.data?.count} next={list.data?.next} disabled={list.isFetching} />
      {confirming && list.isSuccess ? <ConfirmDialog open tone="danger"
        title={confirming.item.description} confirmLabel={resolve.error && isRetryable(resolve.error) ? t`Retry` : resolutionLabel[confirming.action]}
        message={confirming.action === "decline" ? t`This clears the request and lets someone else claim the item.`
          : confirming.action === "dispose" ? disposeText(confirming.item)
          : t`This records who collected the item and closes it in lost and found.`}
        pending={resolve.isPending} error={resolve.error}
        onCancel={() => setConfirming(null)} onConfirm={() => resolve.mutate(confirming)}>
        {confirming.action === "dispose" ? <Field className="mt-4" label={t`What happened to it`} optional hint={t`Kept in the history, for example "Given to charity".`}><input className="desk-input" maxLength={200} value={disposalNote}
          onChange={(event) => setDisposalNote(event.target.value)} /></Field> : null}
      </ConfirmDialog> : null}
    </section>
  </div>;
}
