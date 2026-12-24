import { ph, t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { ActionControl, ErrorBlock, Modal } from "../../components/ui";
import { GALLERY_ACCEPT, imageUploadMime } from "../../components/ui/galleryUpload";
import { memberRequest, tenantPublicRequest } from "../../lib/api";
import { ContactFields } from "../inventory/ContactFields";
import { useContactRequest } from "../inventory/useContactRequest";
import { useRequestDraft } from "../inventory/useRequestDraft";
import { uploadToStorage, type PrintUpload } from "../printing/publicApi";
import { isRetryable, StructuredApiError } from "../../lib/api/errors";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

/** Where the report comes from: the member's own loan, booking, machine job or machine session (#103, 220(d)2),
 * or any machine of a space where they are an active member (decision 2139). `product_id` alone is the item's own page:
 * the server finds the person's newest loan of it (decision 2267). */
export type ReportSource = { makerspace_id?: number; makerspace_slug?: string }
  & ({ loan_id: number } | { booking_token: string } | { machine_job_id: number } | { machine_session_id: number }
    | { machine_id: number } | { product_id: number });
type LoanItem = { product_id: number; asset_id: number | null; name: string };

type Guest = { slug: string; proof: { contact_email?: string; email_code?: string } };
type StagedPhoto = { photo_token: string; upload: PrintUpload; max_bytes: number };

async function uploadPhoto(source: ReportSource, file: File, guest?: Guest) {
  const about = { content_type: imageUploadMime(file), size: file.size };
  const staged = guest
    ? await tenantPublicRequest<StagedPhoto>(guest.slug, `/public/${encodeURIComponent(guest.slug)}/issues/photos`,
      { method: "POST", body: JSON.stringify({ ...about, ...guest.proof }) })
    : await memberRequest<StagedPhoto>("/member/issues/photos", { method: "POST",
      body: JSON.stringify({ makerspace_id: source.makerspace_id, makerspace_slug: source.makerspace_slug, ...about }) });
  if (file.size > staged.max_bytes) throw new Error(t`${ph({ fileName: file.name })} is too large.`);
  await uploadToStorage({ ...staged.upload, fields: staged.upload.fields ?? {} }, file);
  return staged.photo_token;
}

/**
 * "Report a problem" on something the member used. The space's manager is told; the
 * member gets an email when it is fixed. Shown only while the area's issue reporting is on.
 */
export function ReportProblem({ source, label = t`Report a problem`, guestSlug }: { source: ReportSource; label?: string;
  /** A space without member accounts: the person proves an email address instead of signing in (#80). */ guestSlug?: string }) {
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" className="desk-button-ghost min-h-11" onClick={() => setOpen(true)}>{label}</button>
    {open ? <ReportDialog source={source} guestSlug={guestSlug} onClose={() => setOpen(false)} /> : null}
  </>;
}

function ReportDialog({ source, guestSlug, onClose }: { source: ReportSource; guestSlug?: string; onClose: () => void }) {
  const contactDraft = useRequestDraft();
  const contact = useContactRequest(guestSlug ?? "", contactDraft, Boolean(guestSlug));
  const proven = !guestSlug || Boolean(contactDraft.contactName.trim() && contactDraft.contactEmail.trim() && /^\d{6}$/.test(contactDraft.emailCode));
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [item, setItem] = useState("");
  const attempt = useRef<{ intent: string; files: File[]; key: string; photos?: string[] } | null>(null);
  const submitting = useRef(false);
  const [state, setState] = useState<{ busy: boolean; error: string; done: boolean }>({ busy: false, error: "", done: false });
  useUnsavedWork(!state.done && [title, description, contactDraft.contactName, contactDraft.contactEmail].some(Boolean));
  const loanId = "loan_id" in source ? source.loan_id : null;
  const items = useQuery({ queryKey: ["member", "issue-loan-items", loanId], enabled: loanId !== null,
    queryFn: () => memberRequest<LoanItem[]>(`/member/issues/loan-items?makerspace=${source.makerspace_id}&loan=${loanId}`) });
  const choices = items.data ?? [];
  async function submit() {
    if (submitting.current) return;
    submitting.current = true;
    setState({ busy: true, error: "", done: false });
    try {
      const chosen = choices.find(row => `${row.product_id}:${row.asset_id ?? ""}` === item) ?? (choices.length === 1 ? choices[0] : undefined);
      const report = { ...source, title: title.trim(), description: description.trim(),
        ...(chosen ? chosen.asset_id ? { asset_id: chosen.asset_id } : { product_id: chosen.product_id } : {}) };
      const proof = { contact_email: contactDraft.contactEmail.trim(), email_code: contactDraft.emailCode };
      const guest = guestSlug ? { slug: guestSlug, proof } : undefined;
      const intent = JSON.stringify([report, guest]);
      if (attempt.current?.intent !== intent || attempt.current.files !== files) {
        attempt.current = { intent, files, key: crypto.randomUUID() };
      }
      const current = attempt.current;
      current.photos ??= await Promise.all(files.map(file => uploadPhoto(source, file, guest)));
      if (guest) await tenantPublicRequest(guest.slug, `/public/${encodeURIComponent(guest.slug)}/issues`, { method: "POST",
        body: JSON.stringify({ ...report, ...proof, contact_name: contactDraft.contactName.trim(), photos: current.photos }) });
      else await memberRequest("/member/issues", { method: "POST", headers: { "Idempotency-Key": current.key },
        body: JSON.stringify({ ...report, photos: current.photos }) });
      setState({ busy: false, error: "", done: true });
    } catch (problem) {
      const reused = problem instanceof StructuredApiError && problem.status === 409 && problem.code === "idempotency_key_reused";
      setState({ busy: false, error: reused ? t`This submission belongs to an existing report. Check your reports before sending another.`
        : problem instanceof Error ? problem.message : t`Couldn't send the report. Try again.`, done: false });
    } finally {
      submitting.current = false;
    }
  }
  const ready = proven && !!title.trim() && (loanId === null || items.isSuccess && (choices.length === 1 || choices.some(row => `${row.product_id}:${row.asset_id ?? ""}` === item)));
  // A blocked Send says what is missing (loading and "no items" already speak for themselves above). ActionControl
  // keeps it focusable while blocked, so the reason is heard on Tab (line-web-04a-r2 F6).
  const reason = ready ? "" : !title.trim() ? t`Say what's wrong to send the report.` : choices.length > 1 ? t`Choose which item has the problem.`
    : !proven ? t`Add your name, your email and the code we send you.` : "";
  return <Modal open busy={state.busy} title={t`Report a problem`} onClose={onClose}>
    {state.done ? <div className="grid gap-3"><LiveStatus>{t`Thanks. The space has your report and will email you when it is fixed.`}</LiveStatus>
      <div className="flex justify-end"><button type="button" className="desk-button-primary" onClick={onClose}>{t`Done`}</button></div></div>
      : <form className="grid gap-3" onSubmit={event => { event.preventDefault(); if (ready) void submit(); }}>
        {guestSlug ? <p className="text-sm text-muted">{"machine_id" in source ? t`For people who booked this machine. Use the email address of your booking.`
          : t`For people who borrowed this item. Use the email address of your request.`}</p> : null}
        {items.error ? <ErrorBlock error={items.error} onRetry={isRetryable(items.error) ? () => { void items.refetch(); } : undefined} /> : null}
        {loanId !== null && items.isLoading ? <LiveStatus className="text-sm text-muted">{t`Loading items on this loan…`}</LiveStatus> : null}
        {loanId !== null && items.isSuccess && !choices.length ? <LiveStatus className="text-sm text-muted">{t`No items from this loan are available to report.`}</LiveStatus> : null}
        {choices.length > 1 ? <label className="eyebrow grid gap-1">{t`Which item`}<select className="desk-input" value={item}
          onChange={event => setItem(event.target.value)}><option value="">{t`Choose`}</option>
          {choices.map(row => <option key={`${row.product_id}:${row.asset_id ?? ""}`} value={`${row.product_id}:${row.asset_id ?? ""}`}>{row.name}</option>)}
        </select></label> : null}
        <label className="eyebrow grid gap-1">{t`What's wrong`}<input className="desk-input" maxLength={200} value={title}
          onChange={event => setTitle(event.target.value)} /></label>
        <label className="eyebrow grid gap-1">{t({ id: "repairs.report.detailsOptional", message: "Details (optional)" })}<textarea className="desk-input min-h-24" maxLength={4000} value={description}
          onChange={event => setDescription(event.target.value)} /></label>
        <label className="eyebrow grid gap-1">{t`Photos (optional)`}<input className="desk-input" type="file" accept={GALLERY_ACCEPT}
          multiple onChange={event => setFiles(Array.from(event.target.files ?? []).slice(0, 6))} /></label>
        {contact.details ? <ContactFields contact={contact.details} report /> : null}
        {state.error ? <p role="alert" className="text-sm text-danger">{state.error}</p> : null}
        <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
          <button type="button" className="desk-button-ghost" disabled={state.busy} onClick={onClose}>{t`Cancel`}</button>
          <ActionControl submit primary action={{ label: t`Send report`, disabled: !ready, disabledReason: reason || undefined,
            pending: state.busy, pendingLabel: t`Sending…` }} />
        </div>
      </form>}
  </Modal>;
}
