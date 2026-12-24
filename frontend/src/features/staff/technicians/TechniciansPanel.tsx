import { t } from "@lingui/core/macro";
import { useState } from "react";

import { ListLayout } from "../../../components/layouts";
import { ListRow, StatusPill } from "../../../components/ui";
import type { Makerspace } from "../panels/shared";
import { opsQueryState } from "../opsPresentation";
import { TechnicianForm } from "./TechnicianForm";
import { CHANNEL_LABELS, useTechnicians, type Channel } from "./techniciansApi";

/**
 * The technician directory (#98): in-house people and outside contractors, what they cover,
 * and which channels they can be reached on. Contractors never sign in; a chat channel works
 * only after their one-time opt-in.
 */
export function TechniciansPanel({ makerspace, canSetCoverage }: { makerspace: Makerspace; canSetCoverage: boolean }) {
  const list = useTechnicians(makerspace.id);
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const rows = list.data ?? [];
  const technician = rows.find(row => row.id === editing);
  return <>
    <ListLayout header={{ title: t`Technicians`, subtitle: t`Who you send repairs to. Email always works; chat needs their opt-in.`,
      primary: { label: t`Add technician`, icon: "Plus", onClick: () => setEditing("new") } }}
      state={opsQueryState(list, t`technicians`)} isEmpty={!rows.length}
      empty={{ message: t`No technicians yet. Add an in-house Technician or an outside contractor.` }}
      body={{ kind: "rows", rows: rows.map(row => <ListRow key={row.id} title={row.name} onClick={row.outside_my_unit ? undefined : () => setEditing(row.id)}
        identity={{ kind: "icon", icon: "HardHat", tone: row.kind === "in_house" ? "accent" : "neutral" }}
        meta={[row.kind === "in_house" ? t`In-house` : t`Contractor`, row.coverage.map(item => item.label).join(", ") || t`No coverage set`,
          ...(row.outside_my_unit ? [t`Outside your unit`] : [])].join(" · ")}
        right={<span className="flex flex-wrap gap-1.5">{(Object.keys(CHANNEL_LABELS()) as Channel[]).filter(channel => row.consent[channel])
          .map(channel => <StatusPill key={channel} tone="success" label={CHANNEL_LABELS()[channel]} />)}
          {row.opt_in_pending ? <StatusPill tone="warn" label={t`Opt-in sent`} /> : null}</span>} />) }} />
    {editing === "new" || technician ? <TechnicianForm key={editing} makerspaceId={makerspace.id} technician={technician ?? null}
      canSetCoverage={canSetCoverage} onClose={() => setEditing(null)} /> : null}
  </>;
}
