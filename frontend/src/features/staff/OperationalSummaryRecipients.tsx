import { ph, t } from "@lingui/core/macro";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { staffRequest } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { listStaffRoles, type StaffRoleRow } from "./panels/staffRoles/staffRolesApi";
import type { OperationalNotices } from "../deployment/emailSettings";
import { LiveStatus } from "../../components/ui/LiveStatus";

async function managers(space: number) {
  const result: StaffRoleRow[] = [];
  for (let page = 1; ; page++) {
    const rows = await listStaffRoles(space, page, false);
    result.push(...rows.results.filter(row => row.status === "active" && row.roles.includes("space_manager")));
    if (!rows.next) return result;
  }
}

export function OperationalSummaryRecipients({ value, disabled, onChange }: {
  value: OperationalNotices; disabled: boolean; onChange: (value: OperationalNotices) => void;
}) {
  const [space, setSpace] = useState(0);
  const spaces = useQuery({ queryKey: ["staff", "makerspaces"],
    queryFn: () => staffRequest<{ id: number; name: string }[]>("/admin/makerspaces"), retry: false });
  const contacts = useQuery({ queryKey: ["staff-roles", space, "operational-summary-contacts"],
    queryFn: () => managers(space), enabled: space > 0, retry: false });
  const selected = value.space_summaries?.[String(space)];
  const set = (ids?: number[]) => {
    const next = { ...value.space_summaries };
    if (ids === undefined) delete next[String(space)]; else next[String(space)] = ids;
    onChange({ ...value, space_summaries: next });
  };
  const known = new Set(contacts.data?.map(row => row.user_id));
  const stale = (selected ?? []).filter(id => !known.has(id));
  return <fieldset disabled={disabled} className="grid gap-2 rounded-lg border border-line p-3">
    <legend>{t`Optional quota summary recipients`}</legend>
    <p className="text-sm text-muted">{t`This list only narrows optional summaries. Required quota email still reaches every current space manager. Access is checked again before delivery.`}</p>
    {spaces.isPending ? <LiveStatus>{t`Loading spaces…`}</LiveStatus> : null}
    {spaces.error ? <p role="alert">{spaces.error.message} <button type="button" className="desk-button" onClick={() => { void spaces.refetch(); }}>{t`Try again`}</button></p> : null}
    <label className="grid gap-1">{t`Space`}
      <select className="desk-input" value={space} onChange={event => setSpace(Number(event.target.value))}>
        <option value={0}>{t`Choose a space`}</option>
        {spaces.data?.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
      </select>
    </label>
    {space > 0 ? <>
      <label className="flex min-h-11 items-center gap-2"><input type="checkbox" checked={selected === undefined}
        onChange={event => set(event.target.checked ? undefined : [])} /> {t`All current space managers`}</label>
      {contacts.isPending ? <LiveStatus>{t`Loading managers…`}</LiveStatus> : null}
      {contacts.error ? <p role="alert">{contacts.error.message} <button type="button" className="desk-button" onClick={() => { void contacts.refetch(); }}>{t`Try again`}</button></p> : null}
      {contacts.isSuccess && selected !== undefined ? <>
        <p className="text-sm text-muted">{t`Select up to 50 managers. An empty selection turns off optional summaries for this space.`}</p>
        {contacts.data.map(row => <label className="flex min-h-11 items-center gap-2" key={row.user_id}><input type="checkbox" checked={selected.includes(row.user_id)}
          disabled={!selected.includes(row.user_id) && selected.length >= 50}
          onChange={event => set(event.target.checked ? [...selected, row.user_id] : selected.filter(id => id !== row.user_id))} /> {row.display_name || row.username}</label>)}
        {stale.map(id => <button type="button" className="desk-button justify-self-start" key={id} onClick={() => set(selected.filter(value => value !== id))}>
          {t`Remove unavailable account ${ph({ accountId: formatNumber(id) })}`}
        </button>)}
      </> : null}
    </> : null}
  </fieldset>;
}
