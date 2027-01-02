import { ph, plural, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ActionControl, ConfirmDialog, EmptyState, ErrorText, Field, StatusPill } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { formatDate } from "../../../lib/format";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { useOperationId } from "../../staff/eventProgramme/useOperationId";
import { guestErrorText } from "../../guestPasses/api";
import { MembershipPagination } from "../../staff/MembershipPagination";
import { useUnitLimited } from "../../staff/units/unitLimit";
import { communityKeys, communityStaffApi } from "../api";
import { entryStatusLabel, hoursLabel } from "../labels";
import { VolunteerCredits } from "./VolunteerCredits";
import { LogoLoader } from "../../../components/LogoLoader";
import { useUnsavedForm } from "../../../lib/unsavedWork";

/** Members › Volunteering (decision 223 k): approve logged hours, import verified event shifts, credits. */
export function VolunteerQueue({ makerspaceId, currentUserId }: { makerspaceId: number; currentUserId?: number }) {
  const client = useQueryClient();
  const [status, setStatus] = useState("pending");
  const [rejecting, setRejecting] = useState<{ id: number; reason: string } | null>(null);
  const [page, setPage] = useState(1);
  const [log, setLog] = useState({ member: "", minutes: "", day: "", description: "" });
  useUnsavedForm(log);
  const hours = useQuery({ queryKey: communityKeys.hours(makerspaceId, status, page), queryFn: () => communityStaffApi.hours(makerspaceId, status, page) });
  const refresh = () => client.invalidateQueries({ queryKey: communityKeys.all(makerspaceId) });
  const decide = useMutation({ mutationFn: ({ id, approve, note }: { id: number; approve: boolean; note?: string }) => communityStaffApi.decide(makerspaceId, id, approve, note),
    onSuccess: () => { setRejecting(null); return refresh(); } });
  const importShifts = useMutation({ mutationFn: () => communityStaffApi.importShifts(makerspaceId), onSuccess: refresh });
  // The import covers the whole space, so the server refuses it for staff limited to a unit; say so up front.
  const unitLimited = useUnitLimited(makerspaceId);
  const operationId = useOperationId();
  const adding = useRef(false);
  const member = parseIntegerDraft(log.member, 1).value;
  const minutes = parseIntegerDraft(log.minutes, 1, 1440).value;
  const add = useMutation({
    mutationFn: () => {
      const input = { member_id: member ?? 0, minutes: minutes ?? 0, worked_on: log.day, description: log.description.trim() };
      return communityStaffApi.logHours(makerspaceId, input, operationId({ makerspaceId, input }));
    },
    onSettled: () => { adding.current = false; },
    onSuccess: () => { operationId(null); setLog({ member: "", minutes: "", day: "", description: "" }); void refresh(); },
  });
  const rows = hours.isError ? [] : hours.data?.results ?? [];
  const errors = placeFieldErrors(add.error, ["member_id", "minutes", "worked_on", "description"], add.error ? guestErrorText(add.error) : "");
  // Decision 2187: nobody approves their own hours; the server answers 403, this says so up front.
  const ownLog = currentUserId !== undefined && member === currentUserId;
  const ownReason = t({ id: "community.volunteer.ownHours", message: "Someone else must approve your volunteer hours." });
  const ready = Boolean(member !== null && minutes !== null && log.day && !add.isPending && !ownLog);
  const invalidPage = useStepBackPage(hours, page, setPage);
  const submit = () => {
    if (!ready || adding.current) return;
    adding.current = true;
    add.mutate();
  };
  return <div className="grid gap-5">
    <section aria-label={t`Volunteer hours`} className="grid gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <label className="grid gap-1 text-xs text-muted">{t`Show`}
          <select className="desk-input min-h-11" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
            <option value="pending">{entryStatusLabel("pending")}</option><option value="approved">{entryStatusLabel("approved")}</option>
            <option value="rejected">{entryStatusLabel("rejected")}</option><option value="">{t`All`}</option></select></label>
        <div className="flex flex-wrap items-center gap-2"><ActionControl className="min-h-11" action={{ label: t`Offer verified event shifts`,
          disabled: !hours.isSuccess || unitLimited, disabledReason: unitLimited ? t`Your role is limited to one unit, so you can't change this.` : undefined,
          pending: importShifts.isPending, pendingLabel: t`Importing…`, onClick: () => importShifts.mutate() }} /></div>
      </div>
      {/* line-web-02-r4 F9: a real plural, in a status node that exists before its message so it is announced. */}
      <p role="status" className={importShifts.data ? "text-sm text-muted" : "sr-only"}>{importShifts.data
        ? plural(ph({ created: importShifts.data.created }), { one: "# shift entry added for approval.", other: "# shift entries added for approval." }) : ""}</p>
      {hours.isLoading ? <LogoLoader label={t`Loading volunteer hours…`} size={48} className="min-h-16 py-3" /> : null}
      {hours.isError && !invalidPage ? <ErrorText message={guestErrorText(hours.error)}
        onRetry={isRetryable(hours.error) ? () => void hours.refetch() : undefined} /> : null}
      {hours.isSuccess && !rows.length ? <EmptyState message={status === "pending" ? t`Nothing waiting for approval.` : t`No volunteer hours here.`} /> : null}
      <ul className="grid gap-3">
        {rows.map((row) => <li key={row.id} className="flex flex-wrap items-start gap-3 rounded-2xl border border-line bg-panel p-4">
          <div className="min-w-0 flex-1 basis-56">
            <p className="title-section break-words">{row.member_name}</p>
            <p className="text-sm text-muted">{hoursLabel(row.minutes)} · {formatDate(row.worked_on)}{row.source === "event_shift" ? ` · ${t`Event shift`}` : ""}</p>
            {row.description ? <p className="text-sm text-ink">{row.description}</p> : null}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill tone={row.status === "approved" ? "success" : row.status === "rejected" ? "danger" : "warn"} label={entryStatusLabel(row.status)} />
            {row.status === "pending" ? <>
              <ActionControl primary className="min-h-11" action={{ label: t`Approve`, disabled: decide.isPending || row.member === currentUserId,
                disabledReason: row.member === currentUserId ? ownReason : undefined, onClick: () => decide.mutate({ id: row.id, approve: true }) }} />
              <button type="button" className="desk-button-ghost min-h-11" disabled={decide.isPending} onClick={() => { decide.reset(); setRejecting({ id: row.id, reason: "" }); }}>{t`Reject`}</button>
            </> : null}
          </div>
        </li>)}
      </ul>
      <MembershipPagination label={t`volunteer hours`} page={page} count={hours.data?.count} next={hours.data?.next} previous={hours.data?.previous} fetching={hours.isFetching} onPage={setPage} />
    </section>
    {hours.isSuccess ? <form aria-label={t`Log hours for a member`} className="grid gap-3 rounded-2xl border border-line p-4" onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <h3 className="title-section">{t`Log hours for a member`}</h3>
      <p className="text-sm text-muted">{t`Hours you log are approved at once and may convert into a credit.`}</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label={t`Member's account number`} error={errors.on("member_id")}><NumberTextInput min={1} value={log.member} onChange={(text) => setLog({ ...log, member: text })} /></Field>
        <Field label={t`Minutes`} error={errors.on("minutes")}><NumberTextInput min={1} max={1440} value={log.minutes} onChange={(text) => setLog({ ...log, minutes: text })} /></Field>
        <Field label={t`Day`} error={errors.on("worked_on")}><input className="desk-input" type="date" value={log.day} onChange={(event) => setLog({ ...log, day: event.target.value })} /></Field>
      </div>
      <Field label={t`What they did (optional)`} error={errors.on("description")}><input className="desk-input" maxLength={200} value={log.description} onChange={(event) => setLog({ ...log, description: event.target.value })} /></Field>
      <div className="flex flex-wrap items-center gap-2"><ActionControl submit className="min-h-11" action={{ label: t`Log hours`, disabled: !ready,
        disabledReason: ownLog ? ownReason : undefined, pending: add.isPending, pendingLabel: t`Saving…` }} /></div>
      {errors.general ? <ErrorText message={errors.general}
        onRetry={add.error && isRetryable(add.error) && ready ? submit : undefined} /> : null}
    </form> : null}
    {rejecting !== null && hours.isSuccess ? <ConfirmDialog open tone="danger" title={t`Reject`} confirmLabel={decide.error && isRetryable(decide.error) ? t`Retry` : t`Reject`}
      message={t`Rejected hours stay in the history and do not earn credit.`} error={decide.error} pending={decide.isPending}
      onCancel={() => { decide.reset(); setRejecting(null); }} onConfirm={() => decide.mutate({ id: rejecting.id, approve: false, note: rejecting.reason.trim() })}>
      <Field className="mt-4" label={t`Reason`} optional hint={t`The member sees this next to the rejected hours.`}><input className="desk-input" maxLength={200} value={rejecting.reason}
        onChange={(event) => setRejecting({ ...rejecting, reason: event.target.value })} /></Field>
    </ConfirmDialog> : null}
    {rejecting === null && decide.error ? <ErrorText message={guestErrorText(decide.error)}
      onRetry={isRetryable(decide.error) && decide.variables ? () => decide.mutate(decide.variables!) : undefined} /> : null}
    {importShifts.error ? <ErrorText message={guestErrorText(importShifts.error)}
      onRetry={isRetryable(importShifts.error) ? () => importShifts.mutate() : undefined} /> : null}
    <VolunteerCredits makerspaceId={makerspaceId} />
  </div>;
}
