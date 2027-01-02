// Programme members: status chips with counts, search (ID number or exact email), the table,
// a bulk bar (approve, reject, revoke, renew, email, download) and "Add a person".
import { formatLocale } from "../../../lib/format";
import { ph, plural, t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { ActionControl, Badge, ConfirmDialog, ErrorBlock, ErrorText, OverflowMenu, PagePager } from "../../../components/ui";
import { ActionDialog } from "../../staff/platformSpaces/ActionDialog";
import { useJobSubmissionKey } from "../../machine-jobs/useJobSubmissionKey";
import { useStartCardJob } from "../../cards/cardJobs";
import { SheetPreviewDialog } from "../../cards/SheetPreviewDialog";
import { StaffPhotoDialog } from "../../cards/StaffPhotoDialog";
import { downloadProgrammeCard, programmeJobsPath, useAddProgrammeCard, useDecide, useDeleteProgrammeCard, useEraseProgrammeCard, useProgrammeCards,
  type Programme, type ProgrammeCard, type ProgrammeCardStatus } from "./api";
import { RenewAllCards } from "./RenewAllCards";
import { LogoLoader } from "../../../components/LogoLoader";
import { SearchField } from "../../../components/ui/SearchField";
import { isRetryable } from "../../../lib/api/errors";
import { useDebouncedValue } from "../../../lib/useDebouncedValue";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { ScrollRegion } from "../../../components/ui/ScrollRegion";
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { useStepBackPage } from "../../../lib/useStepBackPage";

const STATUS: Record<ProgrammeCardStatus, { label: string; tone: "warn" | "success" | "danger" | "neutral" }> = {
  pending: { label: t`Waiting for approval`, tone: "warn" }, approved: { label: t`Approved`, tone: "success" },
  rejected: { label: t`Not approved`, tone: "neutral" }, revoked: { label: t`Revoked`, tone: "danger" },
};
type ReasonedDecision = { action: "reject" | "revoke"; ids: number[]; name?: string };
const needsReason = (action: string): action is ReasonedDecision["action"] => action === "reject" || action === "revoke";

/** Names the one person, or says how many cards, so nobody decides about the wrong card (screens-08 F7). */
function reasonedCopy({ action, ids, name }: ReasonedDecision) {
  const count = ids.length;
  if (action === "reject") return { confirm: t`Reject`, title: name ? t`Reject ${name}'s request?` : plural(count, { one: "Reject # request?", other: "Reject # requests?" }) };
  return { confirm: t`Revoke`, title: name ? t`Revoke ${name}'s card?` : plural(count, { one: "Revoke # card?", other: "Revoke # cards?" }) };
}

export function ProgrammeMembers({ programme }: { programme: Programme }) {
  const [status, setStatus] = useState<"" | ProgrammeCardStatus>("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selectedIds, setSelected] = useState<number[]>([]);
  const [deciding, setDeciding] = useState<ReasonedDecision | null>(null);
  const [emailing, setEmailing] = useState(false);
  const [photoFor, setPhotoFor] = useState<ProgrammeCard | null>(null);
  const [sheetFor, setSheetFor] = useState<number[] | null>(null);
  const client = useQueryClient();
  const query = useDebouncedValue(search.trim(), 300);
  const cards = useProgrammeCards(programme.id, status, query, page);
  useStepBackPage(cards, page, setPage);
  const decide = useDecide(programme.id);
  const remove = useDeleteProgrammeCard(programme.id);
  const [deleting, setDeleting] = useState<ProgrammeCard | null>(null);
  const erase = useEraseProgrammeCard(programme.id);
  const [erasing, setErasing] = useState<ProgrammeCard | null>(null);
  const jobKey = useJobSubmissionKey();
  const starting = useRef(false);
  const startJob = useStartCardJob(programmeJobsPath(programme.id), jobKey.keyFor);
  const manage = programme.can_manage;
  const rows = cards.data?.results ?? [];
  const selected = rows.filter(row => selectedIds.includes(row.id)).map(row => row.id);
  // The server mails and zips approved cards only, so only those are counted and sent (screens-08-r2 F4).
  const approved = rows.filter(row => row.status === "approved" && selected.includes(row.id)).map(row => row.id);
  const leftOut = selected.length - approved.length;
  const leftOutText = plural(leftOut, { one: "# selected card is not approved. It gets no email and is not in the ZIP.", other: "# selected cards are not approved. They get no email and are not in the ZIP." });
  const noneApproved = approved.length ? {} : { disabled: true, disabledReason: t`Only approved cards can be emailed or downloaded.` };
  const clearSelection = () => { setSelected([]); setDeciding(null); setEmailing(false); setSheetFor(null); };
  const clearFilters = () => { setStatus(""); setSearch(""); setPage(1); clearSelection(); };
  function queueJob(kind: "email" | "zip") {
    if (starting.current || !approved.length) return;
    starting.current = true;
    startJob.mutate({ kind, card_ids: [...approved].sort((a, b) => a - b) }, {
      onSuccess: () => jobKey.reset(),
      onSettled: () => { starting.current = false; },
    });
  }
  const run = (action: string, ids: number[], why = "") => decide.mutate({ action, ids, ...(why ? { reason: why } : {}) },
    { onSuccess: () => { setSelected([]); setDeciding(null); } });
  const ask = (next: ReasonedDecision) => { decide.reset(); setDeciding(next); };
  const only = selected.length === 1 ? rows.find(row => row.id === selected[0])?.name : undefined;
  const reasoned = deciding ? reasonedCopy(deciding) : null;
  const chips: { value: "" | ProgrammeCardStatus; label: string; count: number }[] = [
    { value: "", label: t`All`, count: programme.counts.all }, { value: "pending", label: t`Waiting`, count: programme.counts.pending },
    { value: "approved", label: t`Approved`, count: programme.counts.approved }, { value: "rejected", label: t`Not approved`, count: programme.counts.rejected },
    { value: "revoked", label: t`Revoked`, count: programme.counts.revoked }];

  return <div className="grid gap-3">
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t`Filter by status`}>
      {chips.map((chip) => <button key={chip.value || "all"} type="button" aria-pressed={status === chip.value}
        className={`min-h-11 rounded-full border px-3 text-sm ${status === chip.value ? "border-accent-ink bg-accent-soft text-ink" : "border-line text-muted"}`}
        onClick={() => { setStatus(chip.value); setPage(1); clearSelection(); }}>{chip.label} <span className="tabular-nums">{chip.count}</span></button>)}
      <SearchField className="desk-input min-h-11 min-w-48 flex-1" aria-label={t`Search by ID number or exact email`}
        placeholder={t`ID number or exact email`} value={search} onChange={(event) => { setSearch(event.target.value); setPage(1); clearSelection(); }} />
    </div>
    {manage ? <AddPerson programmeId={programme.id} /> : null}
    {manage && !selected.length && programme.counts.approved ? <div className="flex flex-wrap items-center gap-2">
      <button type="button" className="desk-button min-h-11" onClick={() => setSheetFor([])}>{t`Print sheet of all approved cards…`}</button>
      <RenewAllCards programmeId={programme.id} approved={programme.counts.approved} />
    </div> : null}
    {manage && selected.length ? <div className="flex flex-wrap items-center gap-2 rounded-control border border-line bg-surface p-2 text-sm" role="region" aria-label={t`Selected cards`}>
      <span className="font-semibold text-ink">{plural(ph({ count: selected.length }), { one: "# selected on this page", other: "# selected on this page" })}</span>
      {["approve", "reject", "revoke", "renew"].map((action) => <button key={action} type="button" className="desk-button min-h-11"
        disabled={decide.isPending} onClick={() => (needsReason(action) ? ask({ action, ids: selected, name: only }) : run(action, selected))}>
        {action === "approve" ? t`Approve` : action === "reject" ? t`Reject…` : action === "revoke" ? t`Revoke…` : t`Renew`}</button>)}
      <ActionControl action={{ label: t`Email…`, onClick: () => setEmailing(true), disabled: startJob.isPending, ...noneApproved }} />
      <ActionControl action={{ label: t`Selected cards (ZIP)`, onClick: () => queueJob("zip"), disabled: startJob.isPending, ...noneApproved }} />
      <button type="button" className="desk-button-ghost min-h-11" onClick={() => setSheetFor(selected)}>{t`Print sheet…`}</button>
      <button type="button" className="desk-button-ghost min-h-11" onClick={clearSelection}>{t`Clear`}</button>
      {approved.length && leftOut ? <p className="basis-full text-muted">{leftOutText}</p> : null}
    </div> : null}
    {startJob.isSuccess ? <LiveStatus className="text-sm text-success-ink">{t`Card job queued.`}</LiveStatus> : null}
    {(!deciding && decide.error) || startJob.error || remove.error || erase.error ? <ErrorBlock error={(deciding ? null : decide.error) ?? startJob.error ?? remove.error ?? erase.error} /> : null}
    {cards.isError ? <ErrorBlock error={cards.error} resource={t`programme cards`} onRetry={isRetryable(cards.error) ? () => void cards.refetch() : undefined} /> : null}
    <ScrollRegion label={t`Programme cards`} className="rounded-card border border-line">
      <table className="w-full text-left text-sm">
        <thead className="bg-surface text-xs text-muted"><tr>
          {manage ? <th className="p-2"><span className="sr-only">{t`Select`}</span></th> : null}
          <th className="p-2">{t`Name`}</th><th className="p-2">{t`ID number`}</th><th className="p-2">{t`Status`}</th><th className="p-2">{t`Valid until`}</th>
          <th className="p-2"><span className="sr-only">{t`Actions`}</span></th></tr></thead>
        <tbody>
          {cards.isLoading ? <tr><td className="p-3 text-muted" colSpan={6}><LogoLoader size={48} className="min-h-16 py-3" /></td></tr> : null}
          {cards.isSuccess && !rows.length ? <tr><td className="p-3 text-muted" colSpan={6}>{status || query
            ? <span className="flex flex-wrap items-center gap-3">{t`No one matches this search or status.`}
              <button type="button" className="desk-button min-h-11" onClick={clearFilters}>{t`Clear filters`}</button></span>
            : t`No one here yet.`}</td></tr> : null}
          {rows.map((card) => <MemberRow key={card.id} card={card} manage={manage} selected={selected.includes(card.id)}
            onToggle={(on) => setSelected((current) => on ? [...current, card.id] : current.filter((id) => id !== card.id))}
            onPhoto={() => setPhotoFor(card)}
            onAction={(action) => (action === "delete" ? setDeleting(card) : action === "erase" ? setErasing(card) : needsReason(action)
              ? ask({ action, ids: [card.id], name: card.name }) : run(action, [card.id]))} />)}
        </tbody>
      </table>
    </ScrollRegion>
    <SheetPreviewDialog open={sheetFor !== null} onClose={() => setSheetFor(null)} jobsPath={programmeJobsPath(programme.id)}
      previewPath={`${programmeJobsPath(programme.id)}/preview`} filter={sheetFor?.length ? { card_ids: sheetFor } : {}}
      title={sheetFor?.length ? t`Print sheet: ${ph({ sheetForCount: sheetFor.length })} selected cards` : t`Print sheet: all approved cards`} />
    {deciding && reasoned ? <ActionDialog title={reasoned.title} confirmLabel={reasoned.confirm} tone="danger"
      message={deciding.action === "reject" ? t`No card is issued.` : t`The card stops working straight away. You can reinstate it later.`}
      reason={{ label: t`Reason (staff only)`, min: 3, max: 300 }} pending={decide.isPending} error={decide.error}
      onCancel={() => { decide.reset(); setDeciding(null); }} onSubmit={why => run(deciding.action, deciding.ids, why)} /> : null}
    <ConfirmDialog open={emailing && approved.length > 0} title={plural(ph({ count: approved.length }), { one: "Email # person their card?", other: "Email # people their cards?" })}
      message={[t`Each person gets their card at the email address on it.`, ...(leftOut ? [leftOutText] : [])].join(" ")} confirmLabel={t`Send emails`}
      onCancel={() => setEmailing(false)} onConfirm={() => { setEmailing(false); queueJob("email"); }} />
    <ConfirmDialog open={deleting !== null} tone="danger" pending={remove.isPending} title={t`Delete ${ph({ deletingName: deleting?.name ?? "" })}'s request?`}
      message={t`This card was never issued, so the request and its photo are deleted for good. Issued cards are revoked instead.`}
      confirmLabel={t`Delete`} onCancel={() => setDeleting(null)}
      onConfirm={() => { if (deleting) remove.mutate(deleting.id, { onSettled: () => setDeleting(null) }); }} />
    <ConfirmDialog open={erasing !== null} tone="danger" pending={erase.isPending}
      title={t({ id: "idProgrammes.erase.title", message: `Erase ${ph({ erasingName: erasing?.name ?? "" })}'s details?` })}
      message={t({ id: "idProgrammes.erase.message", message: "Name, email, answers, photo and card files are deleted for good and the card is revoked. This cannot be undone." })}
      confirmLabel={t({ id: "idProgrammes.erase.confirm", message: "Erase details" })} onCancel={() => setErasing(null)}
      onConfirm={() => { if (erasing) erase.mutate(erasing.id, { onSettled: () => setErasing(null) }); }} />
    <StaffPhotoDialog holderName={photoFor?.name ?? null} photoPath={`/admin/id-programme-cards/${photoFor?.id}/photo`} photoSet={photoFor?.photo_set} cutout={false}
      onClose={() => setPhotoFor(null)} onSaved={() => { setPhotoFor(null); void client.invalidateQueries({ queryKey: ["id-programme-cards", programme.id] }); }} />
    {cards.data ? <PagePager page={page} setPage={next => { setPage(next); clearSelection(); }} count={cards.data.count} /> : null}
  </div>;
}

function MemberRow({ card, manage, selected, onToggle, onAction, onPhoto }: { card: ProgrammeCard; manage: boolean; selected: boolean;
  onToggle: (on: boolean) => void; onAction: (action: string) => void; onPhoto: () => void }) {
  const [downloadError, setDownloadError] = useState(false);
  async function download(format: "pdf" | "png") {
    setDownloadError(false);
    try { await downloadProgrammeCard(card, format); }
    catch { setDownloadError(true); }
  }
  const actions = [
    ...(card.status === "approved" ? [{ label: t`Download PDF`, onClick: () => void download("pdf") },
      { label: t`Download PNG`, onClick: () => void download("png") }] : []),
    ...(manage && card.status === "pending" ? [{ label: t`Approve`, onClick: () => onAction("approve") },
      { label: t`Reject`, confirms: true, onClick: () => onAction("reject") }] : []),
    ...(manage && card.status === "approved" ? [{ label: t`Renew`, onClick: () => onAction("renew") },
      { label: t`Revoke`, confirms: true, tone: "danger" as const, onClick: () => onAction("revoke") }] : []),
    ...(manage && card.status === "revoked" ? [{ label: t`Reinstate`, onClick: () => onAction("reinstate") }] : []),
    ...(manage && (card.status === "pending" || card.status === "approved")
      ? [{ label: card.photo_set ? t`Replace photo` : t`Take or upload photo`, confirms: true, onClick: onPhoto }] : []),
    // Decision 219(h): only a card that was never issued is deleted; an issued one is revoked.
    ...(manage && !card.id_number && !card.issued_at
      ? [{ label: t`Delete request`, confirms: true, tone: "danger" as const, onClick: () => onAction("delete") }] : []),
    // Decision 2231: a card with no account is erased here; a linked one goes with its account.
    ...(manage && !card.linked && card.name ? [{ label: t({ id: "idProgrammes.erase.action", message: "Erase personal details" }),
      confirms: true, tone: "danger" as const, onClick: () => onAction("erase") }] : []),
  ];
  return <tr className="border-t border-line">
    {manage ? <td className="p-2"><input type="checkbox" className="h-5 w-5" aria-label={t`Select ${ph({ cardName: card.name })}`} checked={selected}
      onChange={(event) => onToggle(event.target.checked)} /></td> : null}
    <td className="p-2"><span className="text-ink">{card.name}</span>{!card.linked ? <span className="block text-xs text-muted">{t`Invite not accepted yet`}</span> : null}</td>
    <td className="p-2 tabular-nums">{card.id_number || "—"}</td>
    <td className="p-2"><Badge tone={STATUS[card.status].tone}>{STATUS[card.status].label}</Badge>
      {card.status_reason && (card.status === "rejected" || card.status === "revoked")
        ? <span className="block text-xs text-muted">{card.status_reason}</span> : null}</td>
    <td className="p-2 text-xs text-muted">{card.expires_at ? new Date(card.expires_at).toLocaleDateString(formatLocale()) : card.status === "approved" ? t`No end date` : "—"}</td>
    <td className="p-2">{actions.length ? <OverflowMenu label={t`Actions for ${ph({ cardName: card.name })}`} actions={actions} /> : null}{downloadError ? <ErrorText message={t`Could not download this card.`} /> : null}</td>
  </tr>;
}

function AddPerson({ programmeId }: { programmeId: number }) {
  const add = useAddProgrammeCard(programmeId);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  useUnsavedWork([name, email].some(Boolean));
  const submitting = useRef(false);
  const ready = Boolean(name.trim()) && email.includes("@");
  return <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
    event.preventDefault();
    if (!ready || submitting.current) return;
    submitting.current = true;
    add.mutate({ name: name.trim(), email: email.trim() }, {
      onSuccess: () => { setName(""); setEmail(""); },
      onSettled: () => { submitting.current = false; },
    });
  }}>
    <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Name`}</span>
      <input className="desk-input min-h-11" value={name} maxLength={120} onChange={(event) => setName(event.target.value)} /></label>
    <label className="grid gap-1 text-xs font-semibold text-muted"><span>{t`Email`}</span>
      <input className="desk-input min-h-11" type="email" value={email} onChange={(event) => setEmail(event.target.value)} /></label>
    <button type="submit" className="desk-button min-h-11" disabled={!ready || add.isPending}>{t`Add and invite`}</button>
    {add.error ? <div className="basis-full"><ErrorBlock error={add.error} /></div> : null}
  </form>;
}
