// Version history for a certificate design: the last saved revisions of this kind. Revisions are immutable (issued certificates
// keep the one they were issued with), so "Use this version" loads it into the draft; saving then makes it a NEW revision.
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import type { CardDocument } from "../../../components/card-designer/cardTypes";
import { ConfirmDialog } from "../../../components/ui/ConfirmDialog";
import { RelativeTime } from "../../../components/ui/RelativeTime";
import { fetchRevision, type RevisionRef } from "./certificateStudioApi";

export function CertificateRevisions({ eventId, kind, revisions, currentId, disabled, onUse }: {
  eventId: number; kind: string; revisions: RevisionRef[]; currentId: number | null; disabled: boolean;
  onUse: (document: CardDocument, revision: number) => void;
}) {
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  // F-16: loading a revision over the draft is confirmed in the shared dialog, never `window.confirm`.
  const [asking, setAsking] = useState<RevisionRef | null>(null);
  async function use(row: RevisionRef) {
    setBusy(row.id); setError(null);
    try { onUse(await fetchRevision(eventId, kind, row.id), row.id); }
    catch (failure) { setError(failure instanceof Error ? failure.message : t`That revision couldn't be loaded.`); }
    finally { setBusy(null); }
  }
  if (!revisions.length) return <p className="text-sm text-muted">{t`Nothing saved yet. Each save creates a revision you can come back to.`}</p>;
  return <div className="grid gap-2">
    <p className="text-xs text-muted">{t`Newest first. Issued certificates keep the design they were issued with.`}</p>
    <ul className="grid gap-1">
      {revisions.map((row) => <li key={row.id} className="flex items-center justify-between gap-2 rounded-control border border-line px-2 py-1">
        <span className="min-w-0 text-sm text-ink">{t`Revision ${ph({ id: row.id })}`}{row.id === currentId ? <span className="text-muted">{t` (current)`}</span> : null}
          <span className="block text-xs text-muted"><RelativeTime date={row.created_at} /></span></span>
        <button type="button" className="desk-button-ghost min-h-11" disabled={disabled || busy !== null || row.id === currentId} onClick={() => setAsking(row)}>
          {busy === row.id ? t`Loading…` : t`Use this version`}</button>
      </li>)}
    </ul>
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
    <ConfirmDialog open={asking !== null} title={t`Load this revision?`} confirmLabel={t`Load revision`}
      message={asking ? t`Load saved revision ${ph({ askingId: asking.id })} into your draft? Your unsaved changes are replaced; you can undo it.` : ""}
      onCancel={() => setAsking(null)} onConfirm={() => { const row = asking; setAsking(null); if (row) void use(row); }} />
  </div>;
}
