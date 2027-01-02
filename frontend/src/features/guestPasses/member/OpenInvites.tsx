import { ph, t } from "@lingui/core/macro";

import type { SponsorInvite } from "../api";

/** The addresses a member typed today that still use a place. Every address looks the same here, with or without an account. */
export function OpenInvites({ rows, busy, onTakeBack }: { rows: SponsorInvite[]; busy: boolean; onTakeBack: (email: string) => void }) {
  if (!rows.length) return null;
  return <div className="grid gap-2">
    <h3 className="title-section">{t`Invited today`}</h3>
    <ul className="grid gap-2" aria-label={t`Invited today`}>
      {rows.map((row) => <li key={row.email} className="flex flex-wrap items-center gap-2 rounded-control border border-line p-3 text-sm">
        <span className="min-w-0 flex-1 basis-40 text-ink [overflow-wrap:anywhere]">{row.email}</span>
        <button type="button" className="desk-button-ghost min-h-11" disabled={busy} aria-label={t`Take back the invitation to ${ph({ address: row.email })}`}
          onClick={() => onTakeBack(row.email)}>{t`Take back`}</button>
      </li>)}
    </ul>
  </div>;
}
