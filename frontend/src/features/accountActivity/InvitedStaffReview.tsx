import { t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { formatLocale } from "../../lib/format";
import { ErrorText } from "../../components/ui";
import { revokeStaffRole, staffRoleErrorText } from "../staff/panels/staffRoles/staffRolesApi";

export type InvitedStaff = { membership_id: number; makerspace_id: number; space: string; person: string; role: string; invited_at: string; accepted_at: string };

const when = (value: string) => new Date(value).toLocaleString(formatLocale());

/** After "this wasn't me": roles given by invitations sent then. Each one is confirmed on its own. */
export function InvitedStaffReview({ rows, onRemoved }: { rows: InvitedStaff[]; onRemoved: () => void }) {
  const [asked, setAsked] = useState<number>();
  const remove = useMutation({
    mutationFn: (row: InvitedStaff) => revokeStaffRole(row.makerspace_id, row.membership_id, t`Invited while my account was not safe`),
    onSuccess: () => { setAsked(undefined); onRemoved(); },
  });
  if (!rows.length) return null;
  return <section className="grid gap-2" aria-label={t`Staff invited from your account`}>
    <h2 className="title-section">{t`Staff invited from your account`}</h2>
    <p>{t`These people got a staff role from an invitation sent while your account was not safe. Remove the ones you did not mean.`}</p>
    <ul className="grid gap-2">{rows.map(row => {
      const invited = when(row.invited_at), accepted = when(row.accepted_at), person = row.person;
      return <li key={row.membership_id} className="grid gap-2 rounded-2xl border border-line bg-panel p-4">
        <p className="font-semibold">{person} · {row.role} · {row.space}</p>
        <p className="text-sm text-muted">{t`Invited ${invited}, accepted ${accepted}`}</p>
        {asked === row.membership_id ? <div className="flex flex-wrap gap-2">
          <button type="button" className="desk-button" disabled={remove.isPending} onClick={() => remove.mutate(row)}>{t`Yes, remove ${person}'s staff role`}</button>
          <button type="button" className="desk-button" onClick={() => { setAsked(undefined); remove.reset(); }}>{t`Keep it`}</button>
        </div> : <div><button type="button" className="desk-button" onClick={() => { remove.reset(); setAsked(row.membership_id); }}>{t`Remove staff role`}</button></div>}
        {asked === row.membership_id && remove.error ? <ErrorText message={staffRoleErrorText(remove.error)} /> : null}
      </li>;
    })}</ul>
  </section>;
}
