// Bulk badges for an event (I21): pick who (a status set), then either download a PDF job (one badge per page
// for card and label printers, or A4 / Letter sheets with crop marks) or print the set from this browser, one
// badge per page at the stock size. The status sets are the server's (apps/events/id_cards_preview.py).
import { ph, plural, t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { enqueueReceipt, newReceipt, PX_PER_MM, printNodes, type PrintReceipt } from "../../../components/card-print";
import { CardJobList, useStartCardJob } from "../../cards/cardJobs";
import { qrCodesReady } from "./BadgeCanvas";
import { deskSize } from "./DeskBadgeFace";
import { DeskBadgeFaces } from "./DeskBadgeFaces";
import { designFor, fetchDesk, sendDeskReceipts, STATUS_SETS, type BadgeReceipt, type DeskBadge, type DeskResponse, type StatusSet } from "./deskBadgeApi";
import { useUnitLimited } from "../units/unitLimit";
import { BoxArt } from "../../../components/BoxSpinner";

export function statusSetLabels(): Record<StatusSet, string> {
  return {
    confirmed: t`Confirmed attendees`, attendees_without_crew: t`Attendees without crew`, crew: t`Crew`,
    checked_in: t`Checked in`, not_checked_in: t`Not yet checked in`, all: t`Everyone (confirmed, waitlisted, pending)`,
  };
}

type PrintJob = { size: ReturnType<typeof deskSize>; faces: HTMLElement[]; badges: DeskBadge[] };

export function BulkBadgesPanel({ makerspaceId, eventId, canPrint }: { makerspaceId: number; eventId: number; canPrint: boolean }) {
  const jobsPath = `/admin/events/${eventId}/card-jobs`;
  const start = useStartCardJob(jobsPath);
  const [statusSet, setStatusSet] = useState<StatusSet>("confirmed");
  const [paper, setPaper] = useState<"per_card" | "a4" | "letter">("per_card");
  const [batch, setBatch] = useState<DeskResponse | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [remaining, setRemaining] = useState<PrintJob[]>([]);
  const pages = useRef<HTMLDivElement>(null);
  const labels = statusSetLabels();
  const unitLimited = useUnitLimited(makerspaceId, canPrint);
  if (!canPrint) return null;

  // One receipt per badge (method bulk), sent in batches of 200; what cannot be sent waits in the persistent queue.
  async function reportPrints(data: DeskResponse, badges: DeskBadge[]) {
    const receipts = badges.map((badge) => newReceipt({ registration_id: badge.registration_id, method: "bulk" as const,
      role: badge.role, stock: designFor(data, badge.role)?.design.stock ?? "" }));
    for (let start = 0; start < receipts.length; start += 200) {
      const batch = receipts.slice(start, start + 200);
      try { await sendDeskReceipts(eventId, batch as BadgeReceipt[]); }
      catch { await Promise.all(batch.map((receipt) => enqueueReceipt(`event:${eventId}`, receipt as PrintReceipt))); }
    }
  }

  async function printJobs(data: DeskResponse, jobs: PrintJob[]) {
    for (const [index, job] of jobs.entries()) {
      const result = await printNodes(job.faces, job.size, { title: t`Event badges` });
      if (result === "blocked") {
        setRemaining(jobs.slice(index));
        setMessage(t`Your browser blocked a print window. Try printing the remaining sizes.`);
        return;
      }
      setRemaining(jobs.slice(index + 1));
      await reportPrints(data, job.badges);
    }
  }

  async function printHere() {
    setBusy(true); setMessage(null); setRemaining([]);
    try {
      const data = await fetchDesk(eventId, undefined, statusSet);
      if (!data.badges?.length) { setMessage(t`Nobody matches that set.`); return; }
      if (!data.badges.some((badge) => designFor(data, badge.role))) { setMessage(t`No badge design is published for this event yet.`); return; }
      flushSync(() => { setAttempt((value) => value + 1); setBatch(data); });
      // Let the faces and their QR codes draw, then hand them to the shared print shell.
      // A big batch gets more time; a badge whose code is missing would fail at the door, so then nothing prints.
      if (!await qrCodesReady(pages.current, Math.max(8000, data.badges.length * 100))) {
        const missing = Array.from(pages.current?.children ?? []).filter((node) => node.querySelector("[data-qr-pending]")).length;
        setMessage(plural(ph({ missing }), { one: "The check-in code of # badge could not be drawn, so nothing was printed. Try again.",
          other: "The check-in codes of # badges could not be drawn, so nothing was printed. Try again." }));
        return;
      }
      const jobs = new Map<string, PrintJob>();
      for (const badge of data.badges) {
        const chosen = designFor(data, badge.role);
        const container = pages.current?.querySelector(`[data-registration="${badge.registration_id}"]`);
        if (!chosen || !container?.children.length) continue;
        const size = deskSize(chosen.design);
        const key = `${size.widthMm}×${size.heightMm}`;
        const job = jobs.get(key) ?? { size, faces: [], badges: [] };
        job.faces.push(...Array.from(container.children) as HTMLElement[]);
        job.badges.push(badge);
        jobs.set(key, job);
      }
      await printJobs(data, [...jobs.values()]);
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : t`Could not prepare the badges.`);
    } finally { setBusy(false); }
  }

  return <section className="grid gap-3 rounded-md border border-line p-4" aria-labelledby="bulk-badges-title">
    <h4 id="bulk-badges-title" className="font-semibold text-ink">{t`Print many badges`}</h4>
    {unitLimited ? <p role="note" className="text-sm text-muted">{t({ id: "events.badge.unitOnly", message: "Your role is limited to one unit, so this prints badges for your unit's people only. For anyone else, scan their check-in code at the desk." })}</p> : null}
    <div className="grid gap-2 sm:grid-cols-2">
      <label className="grid gap-1 text-sm text-ink">{t`Who`}
        <select className="desk-input" value={statusSet} onChange={(event) => setStatusSet(event.target.value as StatusSet)}>
          {STATUS_SETS.map((key) => <option key={key} value={key}>{labels[key]}</option>)}</select></label>
      <label className="grid gap-1 text-sm text-ink">{t`Paper`}
        <select className="desk-input" value={paper} onChange={(event) => setPaper(event.target.value as typeof paper)}>
          <option value="per_card">{t`One badge per page (card or label printer)`}</option>
          <option value="a4">{t`A4 sheets with crop marks`}</option><option value="letter">{t`Letter sheets with crop marks`}</option></select></label>
    </div>
    {statusSet === "all" ? <p className="text-sm text-muted">{t`Waitlisted and pending people print as provisional badges, without a check-in code.`}</p> : null}
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button-primary min-h-11" disabled={start.isPending}
        onClick={() => start.mutate({ kind: "bulk_sheet", status_set: statusSet, paper })}>{t`Download PDF`}</button>
      <button type="button" className="desk-button min-h-11" disabled={busy} onClick={() => void printHere()}>{busy ? <><BoxArt size={16} mono />{t`Preparing…`}</> : t`Print from this browser`}</button>
    </div>
    {remaining.length && batch ? <button type="button" className="desk-button justify-self-start" disabled={busy}
      onClick={() => {
        setBusy(true); setMessage(null);
        void printJobs(batch, remaining).catch(cause => {
          setMessage(cause instanceof Error ? cause.message : t`Could not prepare the badges.`);
        }).finally(() => setBusy(false));
      }}>{t`Print remaining sizes`}</button> : null}
    {message || start.error ? <p role="alert" className="text-sm text-danger">{message ?? start.error?.message}</p> : null}
    <CardJobList listPath={jobsPath} />
    <div ref={pages} aria-hidden="true" className="pointer-events-none fixed -left-[10000px] top-0">
      {batch?.badges?.map((badge) => {
        const chosen = designFor(batch, badge.role);
        return chosen ? <div key={`${attempt}-${badge.registration_id}`} data-registration={badge.registration_id}>
          <DeskBadgeFaces badge={badge} design={chosen.design} logos={batch.logos} pxPerMm={PX_PER_MM} />
        </div> : null;
      })}
    </div>
  </section>;
}
