import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { ConfirmDialog, Field } from "../../../components/ui";
import { rowResultLabel } from "./registerModel";
import { StructuredApiError } from "../../../lib/api";
import { lifecycleApi } from "../membershipLifecycleApi";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Row = { id: number; kind: string; state: string; invite_email?: string; user: { display_name?: string; username?: string } | null };
const errorText = (error: unknown) => (error instanceof StructuredApiError ? error.message : t`That did not work.`);

/** X11: approve or reject many join requests at once; each one is decided on its own. */
export function BulkDecideBar({ makerspaceId, rows, onDone }: { makerspaceId: number; rows: Row[]; onDone: () => void }) {
  const open = rows.filter((row) => row.kind === "request" && ["requested", "awaiting_vouches"].includes(row.state));
  const [selected, setSelected] = useState<number[]>([]);
  const [reason, setReason] = useState("");
  useUnsavedWork(open.length > 0 && Boolean(reason.trim()));
  // UX-B: rejecting many applicants at once is confirmed, with the reason they will read shown before it is sent.
  const [confirmReject, setConfirmReject] = useState(false);
  const decide = useMutation({
    mutationFn: (decision: "approve" | "reject") => lifecycleApi.bulkDecide(makerspaceId, selected, decision, reason.trim()),
    onSuccess: () => { setSelected([]); setReason(""); setConfirmReject(false); onDone(); },
  });
  if (!open.length) return null;
  const refused = decide.data?.filter((item) => !item.ok) ?? [];
  const nameOf = (id: number) => {
    const row = rows.find((item) => item.id === id);
    return row?.user?.display_name || row?.user?.username || row?.invite_email || t`Request #${ph({ id })}`;
  };
  const toggle = (id: number) => setSelected((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id]);
  return <fieldset className="my-3 grid gap-2 rounded-xl border border-line p-3">
    <legend className="title-section px-1">{t`Decide several requests`}</legend>
    <div className="flex flex-wrap gap-3">{open.map((row) => <label key={row.id} className="flex min-h-11 items-center gap-2 text-sm">
      <input className="h-4 w-4" type="checkbox" checked={selected.includes(row.id)} onChange={() => toggle(row.id)} />
      {row.user?.display_name || row.user?.username || row.invite_email || t`Request #${ph({ id: row.id })}`}
    </label>)}</div>
    <Field label={t`Reason for rejections (shown to the applicant)`}>
      <input className="desk-input" maxLength={1000} value={reason} onChange={(event) => setReason(event.target.value)} />
    </Field>
    <div className="flex flex-wrap gap-2">
      <button className="desk-button-primary" type="button" disabled={!selected.length || decide.isPending} onClick={() => decide.mutate("approve")}>
        {selected.length ? t`Approve ${ph({ count: selected.length })}` : t`Approve`}</button>
      <button className="desk-button" type="button" disabled={!selected.length || decide.isPending} onClick={() => setConfirmReject(true)}>
        {selected.length ? t`Reject ${ph({ count: selected.length })}` : t`Reject`}</button>
    </div>
    {refused.length ? <ul className="grid gap-1 text-sm text-danger">
      {refused.map((item) => <li key={item.id}>{nameOf(item.id)}: {item.detail || rowResultLabel(item.code)}</li>)}
    </ul> : null}
    {decide.data ? <LiveStatus className="text-sm text-muted">
      {plural(ph({ count: decide.data.length - refused.length }), { one: "# request decided.", other: "# requests decided." })}
      {refused.length ? <>{" "}{plural(ph({ count: refused.length }), { one: "# request was not changed:", other: "# requests were not changed:" })}</> : null}</LiveStatus> : null}
    {decide.error && !confirmReject ? <p role="alert" className="text-sm text-danger">{errorText(decide.error)}</p> : null}
    <ConfirmDialog open={confirmReject} tone="danger" confirmLabel={t`Reject`} pending={decide.isPending} error={decide.error}
      title={plural(ph({ count: selected.length }), { one: "Reject # join request?", other: "Reject # join requests?" })}
      message={reason.trim() ? t`Each applicant is told their request was rejected, with this reason: "${ph({ reason: reason.trim() })}".` : t`Each applicant is told their request was rejected. No reason is given; add one above if they should know why.`}
      onCancel={() => { setConfirmReject(false); decide.reset(); }} onConfirm={() => decide.mutate("reject")} />
  </fieldset>;
}
