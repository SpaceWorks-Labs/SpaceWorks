// "Preview as": draw the certificate for the sample recipient, or for one real recipient of this event's issue plan.
// The server decides who is listed (event authority, eligibility, masked names) and what each one prints; the studio only
// shows the returned tag values on the canvas, so nothing here widens what a staff member could already see.
import { t } from "@lingui/core/macro";
import { UserSearch } from "lucide-react";
import { useState } from "react";

import { ErrorBlock } from "../../../components/ui/ErrorBlock";
import { Modal } from "../../../components/ui/Modal";
import { SearchField } from "../../../components/ui/SearchField";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";
import type { PlannedRow } from "./issueApi";
import { useRecipients } from "./certificateStudioApi";

const option = (on: boolean) => `flex min-h-11 w-full items-center gap-3 rounded-control border px-2 py-2 text-left text-sm text-ink focus-visible:outline-2 focus-visible:outline-focus ${on ? "border-accent-ink bg-accent-soft" : "border-transparent hover:bg-hover"}`;
const key = (row: PlannedRow) => `${row.subject_kind}-${row.subject_id}-${row.kind}-${row.award_id ?? 0}`;

export function CertificatePreviewAs({ eventId, recipient, onRecipient }: {
  eventId: number; recipient: PlannedRow | null; onRecipient: (row: PlannedRow | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const recipients = useRecipients(eventId, open);
  const words = search.toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const rows = (recipients.data?.recipients ?? []).filter((row) => words.every((word) => `${row.name} ${row.kind_title}`.toLocaleLowerCase().includes(word)));
  const choose = (row: PlannedRow | null) => { onRecipient(row); setOpen(false); };
  const label = recipient ? recipient.name : t`Sample recipient`;
  return <>
    <button type="button" className="desk-button min-h-11 max-w-[14rem]" onClick={() => setOpen(true)}>
      <UserSearch size={16} aria-hidden="true" /><span className="truncate">{t`Preview as: ${label}`}</span></button>
    <Modal open={open} onClose={() => setOpen(false)} title={t`Preview as`}>
      <div className="grid gap-3">
        <button type="button" aria-pressed={recipient === null} className={option(recipient === null)} onClick={() => choose(null)}>{t`Sample recipient`}</button>
        <h3 className="text-xs font-semibold text-muted">{t`People who would receive a certificate`}</h3>
        <SearchField className="desk-input min-h-11" value={search} aria-label={t`Search by name or kind`} placeholder={t`Search by name or kind`}
          onChange={(event) => setSearch(event.target.value)} />
        {recipients.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" /> : null}
        {recipients.isError ? <ErrorBlock error={recipients.error} resource={t`recipients`} onRetry={isRetryable(recipients.error) ? () => void recipients.refetch() : undefined} /> : null}
        {recipients.data && !recipients.data.recipients.length ? <p className="text-sm text-muted">{t`No one is waiting for a certificate yet. Attendance, results and roles decide who is listed.`}</p> : null}
        {recipients.data?.recipients.length && !rows.length ? <p className="text-sm text-muted">{t`No one matches “${search}”.`}</p> : null}
        <div className="grid max-h-72 gap-1 overflow-y-auto overscroll-contain">
          {rows.map((row) => <button key={key(row)} type="button" aria-pressed={recipient !== null && key(recipient) === key(row)}
            className={option(recipient !== null && key(recipient) === key(row))} onClick={() => choose(row)}>
            <span className="min-w-0"><span className="block truncate">{row.name}</span>
              <span className="block truncate text-xs text-muted">{[row.kind_title, row.award].filter(Boolean).join(" · ")}</span></span>
          </button>)}
        </div>
        <p className="text-xs text-muted">{t`The page shows what their certificate would print: name, event, dates in the space's timezone, role and award. The number and verification link stay samples.`}</p>
      </div>
    </Modal>
  </>;
}
