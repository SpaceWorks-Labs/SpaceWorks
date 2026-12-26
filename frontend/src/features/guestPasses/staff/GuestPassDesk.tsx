import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from "react";
import { StaffListContext } from "../../staff/StaffListContext";
import { useMutation, useMutationState, useQuery, useQueryClient } from "@tanstack/react-query";

import { EmptyState, ErrorText, Field, Modal, StatusPill } from "../../../components/ui";
import { MembershipPagination } from "../../staff/MembershipPagination";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { guestErrorText, guestKeys, guestStaffApi, type StaffPass } from "../api";
import {
  entitlementSummary, passKindLabel, passStatusLabel, passStatusTone, passWindow, paymentStatusLabel,
} from "../labels";
import { GuestPassIssueDialog } from "./GuestPassIssueDialog";
import { StaffInvitations } from "./StaffInvitations";
import { GuestPassScan } from "./GuestPassScan";
import { LogoLoader } from "../../../components/LogoLoader";
import { BoxArt } from "../../../components/BoxSpinner";
import { SearchField } from "../../../components/ui/SearchField";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { useQueueParams } from "../../staff/useQueueParams";
import { WalkInAccountLink } from "../../staff/WalkInAccountLink";
import { GuestDataRequests } from "../../staff/memberActivity/GuestDataRequests";
import { LiveStatus } from "../../../components/ui/LiveStatus";

const STATUSES = ["", "issued", "active", "expired", "revoked", "converted"];
const KINDS = ["", "event", "sponsored", "day"];

/**
 * Members › Guests (decision 223): the space's guest passes. manage_members on the server;
 * this section exists only while `membership.guest_passes` is on (`communityMemberTabs`).
 */
export function GuestPassDesk({ makerspaceId, dayPassesOn }: { makerspaceId: number; dayPassesOn: boolean }) {
  const client = useQueryClient();
  // DEEP-UX-3: status, kind, page and a selected pass live in the URL, so a desk view is a stable link
  // (the member 360 opens `?section=guests&pass_id=<id>`).
  const [queue, setQueue] = useQueueParams({ pass_status: "", pass_kind: "", pass_page: "1", pass_id: "" });
  const status = queue.pass_status;
  const kind = queue.pass_kind;
  const page = Math.max(1, Number(queue.pass_page) || 1);
  const setPage = (next: number) => setQueue({ pass_page: String(next) });
  const [dialog, setDialog] = useState<"issue" | "sell" | null>(null);
  const [revoking, setRevoking] = useState<{ pass: StaffPass; reason: string } | null>(null);
  // PE5: find a pass by its guest's or sponsor's name (the server's `q`).
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search.trim());
  const filters = { status, kind, ...(q ? { q } : {}), ...(queue.pass_id ? { id: queue.pass_id } : {}), page: String(page) };
  const roster = useQuery({ queryKey: guestKeys.roster(makerspaceId, filters), queryFn: () => guestStaffApi.roster(makerspaceId, filters) });
  const leaving = useStepBackPage(roster, page, setPage);
  const refresh = () => client.invalidateQueries({ queryKey: guestKeys.all(makerspaceId) });
  const stampKey = [...guestKeys.all(makerspaceId), "stamp-waiver"];
  const stamping = useMutationState({ filters: { mutationKey: stampKey, status: "pending", exact: true }, select: mutation => mutation.state.variables });
  const stamp = useMutation({ mutationKey: stampKey, mutationFn: (passId: number) => guestStaffApi.stampWaiver(makerspaceId, passId), onSuccess: refresh });
  const revoke = useMutation({
    mutationFn: ({ passId, reason }: { passId: number; reason: string }) => guestStaffApi.revoke(makerspaceId, passId, reason),
    onSuccess: () => { setRevoking(null); void refresh(); void client.invalidateQueries({ queryKey: ["payments", makerspaceId] }); },
  });
  const withdrawalErrors = placeFieldErrors(revoke.error, ["reason"], revoke.error ? guestErrorText(revoke.error) : "");
  const rows = roster.isError ? [] : roster.data?.results ?? [];
  const pick = (key: "pass_status" | "pass_kind") => (value: string) =>
    setQueue({ ...(key === "pass_status" ? { pass_status: value } : { pass_kind: value }), pass_page: "1", pass_id: "" });
  return <section aria-label={t`Guest passes`} className="grid gap-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="max-w-prose text-sm text-muted">{t`Guests visit on a dated pass: invited by a member, issued for an event, or bought for a day. Passes are not memberships and are not counted as members.`}</p>
      {roster.isSuccess ? <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button-primary min-h-11" onClick={() => setDialog("issue")}>{t`Issue a pass`}</button>
        {dayPassesOn ? <button type="button" className="desk-button min-h-11" onClick={() => setDialog("sell")}>{t`Sell a day pass`}</button> : null}
      </div> : null}
    </div>
    <GuestPassScan makerspaceId={makerspaceId} />
    <StaffInvitations makerspaceId={makerspaceId} />
    <div className="flex flex-wrap gap-3">
      <label className="grid min-w-0 gap-1 text-xs text-muted">{t`Guest or sponsor`}
        <SearchField className="desk-input min-h-11" value={search} onChange={(event) => { setSearch(event.target.value); setQueue({ pass_page: "1", pass_id: "" }); }} /></label>
      <label className="grid gap-1 text-xs text-muted">{t`Status`}
        <select className="desk-input min-h-11" value={status} onChange={(event) => pick("pass_status")(event.target.value)}>
          {STATUSES.map((value) => <option key={value} value={value}>{value ? passStatusLabel(value) : t`All`}</option>)}</select></label>
      <label className="grid gap-1 text-xs text-muted">{t`Kind`}
        <select className="desk-input min-h-11" value={kind} onChange={(event) => pick("pass_kind")(event.target.value)}>
          {KINDS.map((value) => <option key={value} value={value}>{value ? passKindLabel(value) : t`All`}</option>)}</select></label>
    </div>
    {queue.pass_id ? <LiveStatus className="flex flex-wrap items-center gap-2 text-sm text-muted">{t`Showing one pass.`}
      <button type="button" className="desk-button" onClick={() => setQueue({ pass_id: "" })}>{t`Show every pass`}</button></LiveStatus> : null}
    {roster.isLoading ? <LogoLoader label={t`Loading guest passes…`} size={48} className="min-h-16 py-3" /> : null}
    {roster.isError && !leaving ? <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-danger"><p>{guestErrorText(roster.error)}</p>
      {isRetryable(roster.error) ? <button type="button" className="desk-button" onClick={() => void roster.refetch()}>{t`Try again`}</button> : null}</div> : null}
    {roster.isSuccess && !rows.length ? <EmptyState message={status || kind || q ? t`No passes match these filters.` : t`No guest passes yet. Issue one, or let members bring guests.`} /> : null}
    <ul className="grid gap-3">
      {rows.map((row) => <GuestPassRow key={row.id} makerspaceId={makerspaceId} row={row} stamping={stamping.includes(row.id)}
        onStamp={() => stamp.mutate(row.id)} onRevoke={() => { revoke.reset(); setRevoking({ pass: row, reason: "" }); }} />)}
    </ul>
    {stamp.error ? <ErrorText message={guestErrorText(stamp.error)}
      onRetry={isRetryable(stamp.error) && stamp.variables !== undefined ? () => stamp.mutate(stamp.variables!) : undefined} /> : null}
    <MembershipPagination label={t`guest passes`} page={page} count={roster.data?.count} next={roster.data?.next} previous={roster.data?.previous} fetching={roster.isFetching} onPage={setPage} />
    {dialog && roster.isSuccess ? <GuestPassIssueDialog makerspaceId={makerspaceId} mode={dialog} onClose={() => setDialog(null)} /> : null}
    {revoking && roster.isSuccess ? <Modal open title={t`Withdraw ${ph({ holderName: revoking.pass.holder_name || revoking.pass.holder_email })}'s pass`}
      busy={revoke.isPending} onClose={() => setRevoking(null)}>
      <form className="grid gap-3" onSubmit={(event) => {
        event.preventDefault();
        if (revoking.reason.trim() && !revoke.isPending) revoke.mutate({ passId: revoking.pass.id, reason: revoking.reason.trim() });
      }}>
        <p className="text-sm text-muted">{t`The guest can no longer use this pass. Any items they borrowed must still be returned.`}</p>
        <Field label={t`Decision reason`} error={withdrawalErrors.on("reason")}>
          <textarea className="desk-input" required maxLength={255} disabled={revoke.isPending} value={revoking.reason}
            onChange={(event) => setRevoking({ ...revoking, reason: event.target.value })} />
        </Field>
        {withdrawalErrors.general ? <ErrorText message={withdrawalErrors.general}
          onRetry={revoke.error && isRetryable(revoke.error) && revoke.variables ? () => revoke.mutate(revoke.variables!) : undefined} /> : null}
        <div className="flex flex-wrap gap-2">
          <button type="button" className="desk-button" disabled={revoke.isPending} onClick={() => setRevoking(null)}>{t`Cancel`}</button>
          <button type="submit" className="desk-button-danger" disabled={revoke.isPending || !revoking.reason.trim()}>
            {revoke.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Confirm decision`}
          </button>
        </div>
      </form>
    </Modal> : null}
  </section>;
}

function GuestPassRow({ makerspaceId, row, stamping, onStamp, onRevoke }: { makerspaceId: number; row: StaffPass; stamping: boolean; onStamp: () => void; onRevoke: () => void }) {
  const spaceZone = useContext(StaffListContext).makerspace?.timezone; // a pass covers the space's days (space-clock-r2 F5)
  const live = row.status === "active" || row.status === "issued";
  const payment = paymentStatusLabel(row.payment_status);
  return <li className="flex min-w-0 flex-wrap items-start gap-3 rounded-2xl border border-line bg-panel p-4">
    <div className="min-w-0 flex-1 basis-56">
      <p className="title-section break-words">{row.holder_name || row.holder_email}</p>
      <p className="text-sm text-muted [overflow-wrap:anywhere]">{row.holder_email}{row.sponsor_name ? ` · ${t`Guest of ${ph({ sponsorName: row.sponsor_name })}`}` : ""}</p>
      <p className="mt-1 text-sm text-muted">{passWindow(row.valid_from, row.valid_until, spaceZone)} · {entitlementSummary(row.entitlements)}</p>
      {row.holder_is_walk_in && row.holder_email ? <p className="text-sm text-warn-ink">{t({ id: "members.email.unconfirmed", message: "E-mail not confirmed" })}</p> : null}
      {row.revoked_reason ? <p className="mt-1 text-sm text-muted">{t`Reason: ${ph({ revokedReason: row.revoked_reason })}`}</p> : null}
    </div>
    <div className="flex flex-wrap items-center gap-2">
      <StatusPill label={passKindLabel(row.kind)} />
      <StatusPill tone={passStatusTone(row.status)} label={passStatusLabel(row.status)} />
      {payment ? <StatusPill tone={row.payment_status === "pending" ? "warn" : "neutral"} label={payment} /> : null}
      {row.waiver_accepted_at ? <StatusPill tone="success" label={t`Waiver accepted`} />
        : live ? <button type="button" className="desk-button min-h-11" disabled={stamping} onClick={onStamp}>{stamping ? <><BoxArt size={16} mono />{t`Recording…`}</> : t`Waiver accepted at the desk`}</button> : null}
      {live ? <button type="button" className="desk-button-ghost min-h-11" onClick={onRevoke}>{t`Withdraw pass`}</button> : null}
    </div>
    {row.holder_is_walk_in && row.holder_email ? <div className="w-full border-t border-line">
      <WalkInAccountLink makerspaceId={makerspaceId} userId={row.holder_id} email={row.holder_email} /></div> : null}
    {row.holder_is_walk_in ? <GuestDataRequests makerspaceId={makerspaceId} userId={row.holder_id} name={row.holder_name || row.holder_email} /> : null}
  </li>;
}
