import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { LogoLoader } from "../../../components/LogoLoader";
import { EmptyState, Field, PagePager, StatusPill } from "../../../components/ui";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { formatDate } from "../../../lib/format";
import { guestErrorText } from "../../guestPasses/api";
import { lostFoundKeys, lostFoundStaffApi, type LostFoundStatus, type StaffItem } from "./api";

const statusLabel = (status: LostFoundStatus) => ({ found: t`Waiting`, claimed: t`Handed over`, disposed: t`Disposed of` })[status];

/** Members › Lost and found (decision 980): log items, see who asked for them, hand over or dispose. */
export function LostFoundDesk({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [status, setStatus] = useState<string>("found");
  const [page, setPage] = useState(1);
  const [form, setForm] = useState({ description: "", found_location: "", details: "" });
  const [visitor, setVisitor] = useState<{ id: number; name: string } | null>(null);
  const list = useQuery({ queryKey: lostFoundKeys.staff(makerspaceId, status, page), queryFn: () => lostFoundStaffApi.list(makerspaceId, status, page) });
  const refresh = () => client.invalidateQueries({ queryKey: lostFoundKeys.all(makerspaceId) });
  const log = useMutation({
    mutationFn: () => lostFoundStaffApi.log(makerspaceId, { description: form.description.trim(), found_location: form.found_location.trim(), details: form.details.trim() }),
    onSuccess: () => { setForm({ description: "", found_location: "", details: "" }); return refresh(); },
  });
  const handOver = useMutation({
    mutationFn: ({ item, name }: { item: StaffItem; name?: string }) =>
      lostFoundStaffApi.handOver(makerspaceId, item.id, name ? { claimed_by_name: name } : {}),
    onSuccess: () => { setVisitor(null); return refresh(); },
  });
  const dispose = useMutation({ mutationFn: (item: StaffItem) => lostFoundStaffApi.dispose(makerspaceId, item.id, ""), onSuccess: refresh });
  const decline = useMutation({ mutationFn: (item: StaffItem) => lostFoundStaffApi.declineClaim(makerspaceId, item.id), onSuccess: refresh });
  const rows = list.data?.results ?? [];
  const error = log.error ?? handOver.error ?? dispose.error ?? decline.error;
  return <div className="grid gap-5">
    <form className="grid gap-3 rounded-2xl border border-line bg-panel p-4" aria-label={t`Log a found item`}
      onSubmit={(event) => { event.preventDefault(); log.mutate(); }}>
      <Field label={t`What was found`}><input className="desk-input" maxLength={160} required value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t`Where`} optional><input className="desk-input" maxLength={120} value={form.found_location} onChange={(event) => setForm({ ...form, found_location: event.target.value })} /></Field>
        <Field label={t`Details`} optional><input className="desk-input" maxLength={500} value={form.details} onChange={(event) => setForm({ ...form, details: event.target.value })} /></Field>
      </div>
      <div><button type="submit" className="desk-button-primary min-h-11" disabled={log.isPending || !form.description.trim()}>{log.isPending ? t`Saving…` : t`Log item`}</button></div>
    </form>
    <section aria-label={t`Lost and found items`} className="grid gap-3">
      <label className="grid gap-1 text-xs text-muted">{t`Show`}
        <select className="desk-input min-h-11 w-fit" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
          <option value="found">{statusLabel("found")}</option><option value="claimed">{statusLabel("claimed")}</option>
          <option value="disposed">{statusLabel("disposed")}</option><option value="">{t`All`}</option></select></label>
      {list.isLoading ? <LogoLoader label={t`Loading items…`} size={48} className="min-h-16 py-3" /> : null}
      <QueryErrors queries={[list]} />
      {list.isSuccess && !rows.length ? <EmptyState message={t`Nothing here.`} /> : null}
      <ul className="grid gap-3">
        {rows.map((item) => <li key={item.id} className="grid gap-3 rounded-2xl border border-line bg-panel p-4">
          <div className="flex flex-wrap items-start gap-3">
            <div className="min-w-0 flex-1 basis-56">
              <p className="title-section break-words">{item.description}</p>
              <p className="text-sm text-muted">{t`Found ${formatDate(item.found_on)}`}{item.found_location ? ` · ${item.found_location}` : ""}</p>
              {item.claim_requested_by_name ? <p className="text-sm text-ink">{t`${item.claim_requested_by_name} asked for this`}{item.claim_note ? `: ${item.claim_note}` : ""}</p> : null}
              {item.status === "claimed" ? <p className="text-sm text-muted">{t`Handed to ${item.claimed_by_label}`}</p> : null}
              {item.status === "disposed" && item.disposal_note ? <p className="text-sm text-muted">{item.disposal_note}</p> : null}
            </div>
            <StatusPill tone={item.status === "found" ? "warn" : "neutral"} label={statusLabel(item.status)} />
          </div>
          {item.status === "found" ? <div className="flex flex-wrap items-center gap-2">
            {item.claim_requested_by ? <button type="button" className="desk-button-primary min-h-11" disabled={handOver.isPending}
              aria-label={t`Hand ${item.description} to ${item.claim_requested_by_name}`} onClick={() => handOver.mutate({ item })}>{t`Hand over to ${item.claim_requested_by_name}`}</button> : null}
            {item.claim_requested_by ? <button type="button" className="desk-button min-h-11" disabled={decline.isPending}
              aria-label={t`Decline the claim for ${item.description}`} onClick={() => decline.mutate(item)}>{t`Decline claim`}</button> : null}
            <button type="button" className="desk-button min-h-11" aria-label={t`Hand over to someone else: ${item.description}`}
              onClick={() => setVisitor({ id: item.id, name: "" })}>{t`Hand over to someone else`}</button>
            <button type="button" className="desk-button-ghost min-h-11" disabled={dispose.isPending}
              aria-label={t`Dispose of ${item.description}`} onClick={() => dispose.mutate(item)}>{t`Dispose`}</button>
          </div> : null}
          {visitor?.id === item.id ? <form className="flex flex-wrap items-end gap-2" aria-label={t`Collected by`}
            onSubmit={(event) => { event.preventDefault(); handOver.mutate({ item, name: visitor.name.trim() }); }}>
            <Field label={t`Collected by (name)`} className="min-w-48 flex-1"><input className="desk-input" maxLength={80} required value={visitor.name} onChange={(event) => setVisitor({ id: item.id, name: event.target.value })} /></Field>
            <button type="submit" className="desk-button-primary min-h-11" disabled={handOver.isPending || !visitor.name.trim()}>{t`Hand over`}</button>
          </form> : null}
        </li>)}
      </ul>
      <PagePager page={page} setPage={setPage} count={list.data?.count} next={list.data?.next} disabled={list.isFetching} />
      {error ? <p role="alert" className="text-sm text-danger">{guestErrorText(error)}</p> : null}
    </section>
  </div>;
}
