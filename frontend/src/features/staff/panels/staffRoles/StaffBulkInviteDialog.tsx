import { ph, plural, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ErrorText, Field, Modal } from "../../../../components/ui";
import { StructuredApiError, staffRequest } from "../../../../lib/api";
import { MachineScopePicker, type MachineScope } from "./MachineScopePicker";
import { StaffRoleFields, validRoleSet, type RoleDraft } from "./StaffRoleEditor";
import { needsMachineScope, staffRoleErrorText, type StaffRolesPolicy } from "./staffRolesApi";
import { BoxArt } from "../../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../../lib/unsavedWork";

const LIMIT = 50;
type Row = MachineScope & { email: string; role: string };
const NO_MACHINES: MachineScope = { machine_type_ids: [], machine_ids: [] };
type Result = { invited: number; invitation_ids: number[]; delivery: string[] };

/** Emails pasted one per line (or separated by commas/semicolons), as `asha@x.org` or `Asha Rao <asha@x.org>`, deduplicated. */
export function parseEmails(text: string) {
  const seen = new Set<string>();
  return text.replace(/[^,;\n<>]*<\s*([^<>\s]+)\s*>/g, " $1 ").split(/[\s,;]+/).map(value => value.trim()).filter(value => {
    const key = value.toLowerCase();
    if (!value || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/**
 * Decision 248 (C1b): invite up to 50 people by email at once. Every row gets the default role set
 * unless it picks its own role; the server treats the batch as all-or-nothing and names the failing
 * row (its position) on a 409, so nobody is half-invited.
 */
export function StaffBulkInviteDialog({ space, policy, onClose, onDone }: {
  space: number; policy: StaffRolesPolicy; onClose: () => void; onDone: (text: string) => void;
}) {
  const [paste, setPaste] = useState("");
  useUnsavedWork(paste !== "");
  /** How many addresses from the last paste did not fit; they stay in the box (screens-02b F12b). */
  const [left, setLeft] = useState(0);
  const [rows, setRows] = useState<Row[]>([]);
  const [draft, setDraft] = useState<RoleDraft>({ roles: [], machine_type_ids: [], machine_ids: [] });
  const invite = useMutation({
    mutationFn: () => staffRequest<Result>(`/admin/makerspaces/${space}/staff-roles/bulk-invite/`, { method: "POST", body: JSON.stringify({
      invites: rows.map(row => {
        const roles = row.role ? [row.role] : draft.roles;
        // A row with its own role has its own machines; the default ones belong to the default roles only.
        const { machine_type_ids, machine_ids } = needsMachineScope(policy, roles) ? (row.role ? row : draft) : NO_MACHINES;
        return { email: row.email.trim(), roles, machine_type_ids, machine_ids };
      }) }) }),
    onSuccess: result => {
      const failed = result.delivery.filter(status => status !== "sent").length;
      const { invited } = result;
      onDone(failed ? `${plural(ph({ createdCount: invited }), { one: "# invitation created.", other: "# invitations created." })} ${plural(ph({ failed }), {
        one: "# email could not be sent; resend it from Invitations.", other: "# emails could not be sent; resend them from Invitations." })}`
        : plural(ph({ sentCount: invited }), { one: "# invitation sent.", other: "# invitations sent." }));
    },
  });
  const addPasted = () => {
    const next = parseEmails(paste).filter(email => !rows.some(row => row.email.toLowerCase() === email.toLowerCase()));
    const room = LIMIT - rows.length;
    setRows(current => [...current, ...next.slice(0, room).map(email => ({ email, role: "", ...NO_MACHINES }))]);
    setPaste(next.slice(room).join("\n"));
    setLeft(Math.max(0, next.length - room));
  };
  const change = (index: number, patch: Partial<Row>) => setRows(current => current.map((item, at) => at === index ? { ...item, ...patch } : item));
  const usesDefault = rows.some(row => !row.role);
  const ready = rows.length > 0 && rows.every(row => row.email.includes("@")) && (!usesDefault || validRoleSet(policy, draft.roles));
  const failedText = (() => {
    const error = invite.error;
    if (!(error instanceof StructuredApiError) || error.status !== 409 || typeof error.body.failed_id !== "number") return error ? staffRoleErrorText(error) : "";
    const index = error.body.failed_id;
    const cause = typeof error.body.cause === "string" ? error.body.cause : staffRoleErrorText(error);
    return t`Nobody was invited. Row ${ph({ number: index + 1 })} (${ph({ indexEmail: rows[index]?.email ?? "?" })}) could not be invited: ${cause}`;
  })();
  return <Modal open size="xl" title={t`Invite several staff`} onClose={() => { if (!invite.isPending) onClose(); }}>
    <form className="grid gap-4" onSubmit={event => { event.preventDefault(); if (ready && !invite.isPending) invite.mutate(); }}>
      <fieldset disabled={invite.isPending} className="grid min-w-0 gap-4">
        <legend className="sr-only">{t`People to invite`}</legend>
        <Field label={t`Paste email addresses`} hint={t`One per line, or separated by commas. Up to ${LIMIT} people.`}>
          <textarea className="desk-input min-h-24 w-full" value={paste} onChange={event => { setPaste(event.target.value); setLeft(0); }} />
        </Field>
        <button type="button" className="desk-button min-h-11 w-fit" disabled={!paste.trim() || rows.length >= LIMIT} onClick={addPasted}>{t`Add to the list`}</button>
        {rows.length ? <ul className="grid gap-2" aria-label={t`People to invite`}>{rows.map((row, index) => <li key={index}
          className="grid gap-2 rounded-lg border border-line p-2 sm:grid-cols-[1fr_14rem_auto] sm:items-end">
          <Field label={t`Email ${ph({ number: index + 1 })}`}><input className="desk-input w-full" type="email" required maxLength={254} value={row.email}
            onChange={event => change(index, { email: event.target.value })} /></Field>
          <Field label={t`Role`}><select className="desk-input w-full" value={row.role}
            onChange={event => change(index, { role: event.target.value, ...(needsMachineScope(policy, [event.target.value]) ? {} : NO_MACHINES) })}>
            <option value="">{t`Default roles (below)`}</option>
            {policy.grantable_roles.map(role => <option key={role.slug} value={role.slug}>{role.name}</option>)}
          </select></Field>
          <button type="button" className="desk-button min-h-11" onClick={() => setRows(current => current.filter((_, at) => at !== index))}>{t`Remove`}</button>
          {row.role && needsMachineScope(policy, [row.role]) ? <div role="group" className="min-w-0 sm:col-span-3" aria-label={t`Machines for ${ph({ email: row.email })}`}>
            <MachineScopePicker types={policy.machine_types} machines={policy.machines ?? []} value={row} onChange={scope => change(index, scope)} />
          </div> : null}
        </li>)}</ul> : <p className="text-sm text-muted">{t`No one on the list yet.`}</p>}
        <p role="status" className="text-sm text-muted">{t`${ph({ rowsCount: rows.length })} of ${LIMIT}`}
          {left ? <strong className="block text-ink">{plural(ph({ left }), { one: "# address was not added. Invite 50 at a time.", other: "# addresses were not added. Invite 50 at a time." })}</strong> : null}</p>
        <fieldset className="grid gap-2 rounded-lg border border-line p-3">
          <legend className="px-1 text-sm font-semibold">{t`Default roles`}</legend>
          <StaffRoleFields policy={policy} draft={draft} onChange={setDraft} />
        </fieldset>
      </fieldset>
      {failedText ? <ErrorText message={failedText} /> : null}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="desk-button" disabled={invite.isPending} onClick={onClose}>{t`Cancel`}</button>
        <button className="desk-button-primary" disabled={invite.isPending || !ready}>
          {invite.isPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : plural(ph({ rowsCount: rows.length }), { one: "Send # invitation", other: "Send # invitations" })}</button>
      </div>
    </form>
  </Modal>;
}
