import { t } from "@lingui/core/macro";
import { useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, QrCode } from "lucide-react";

import { SegmentedControl } from "../../components/ui";
import QrScanner from "../../components/ui/QrScanner";
import type { PublicToolLoan } from "../../types/inventory";
import { invalidatePublicInventory } from "../staff/queryInvalidation";
import { eligibilityMessage } from "../../lib/eligibilityCopy";
import { publicToolChecklist, publicToolCheckout, publicToolReturn } from "./api";
import { PublicEvidenceUpload } from "./PublicEvidenceUpload";
import { ContactFields } from "./ContactFields";
import { useToolContact } from "./useToolContact";
import { KitChecklistCapture, useKitChecklist, toolChecklistRequest } from "./KitChecklist";
import { ToolCodeEntry } from "./ToolCodeEntry";

type PublicToolScanPanelProps = {
  makerspaceSlug: string;
  // "contact" where the makerspace has no member accounts: no account, confirmed email (#91).
  requestAccess?: "contact";
  /** Account-less checkout is switched off (`inventory.contact_self_checkout`); returns stay open. */
  borrowOff?: boolean;
  makerspaceId?: number;
};

type Mode = "checkout" | "return";

function LoanResult({ loan }: { loan: PublicToolLoan }) {
  return (
    <div className="rounded-xl border border-success bg-success px-3 py-2 text-on-success dark:bg-success-soft dark:text-success-ink">
      <h3 className="title-section break-words text-on-success dark:text-success-ink">
        {loan.status === "returned" ? t`Returned` : t`Checked out`}: {loan.items.map((item) => item.product_name).join(", ") || t`Tool loan`}
      </h3>
      <p className="mt-1 break-all code-text text-xs">{loan.public_token}</p>
      <div className="mt-2 space-y-1">
        {loan.items.map((item, index) => (
          <div className="flex justify-between gap-3 text-sm" key={`${index}-${item.product_name}`}>
            <span className="min-w-0 break-words">{item.product_name}</span>
            <span className="shrink-0 tabular-nums">x{item.quantity}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/** One numbered step. Every step is full width: this panel can be a 300px column beside the catalogue. */
function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <section className="grid min-w-0 gap-3 border-t border-line pt-4">
      <h3 className="flex items-center gap-2 title-section">
        <span aria-hidden="true" className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-surface text-xs font-semibold tabular-nums text-ink">{n}</span>
        {title}
      </h3>
      {children}
    </section>
  );
}

export function PublicToolScanPanel({ makerspaceSlug, requestAccess, borrowOff = false, makerspaceId }: PublicToolScanPanelProps) {
  const queryClient = useQueryClient();
  const contact = useToolContact(makerspaceSlug, requestAccess === "contact");
  const [chosenMode, setMode] = useState<Mode>("checkout");
  const mode: Mode = borrowOff ? "return" : chosenMode;
  const [scannedToken, setScannedToken] = useState("");
  const [scannerOpen, setScannerOpen] = useState(false);
  const [issueUploadId, setIssueEvidenceId] = useState<number | null>(null);
  const [returnUploadId, setReturnEvidenceId] = useState<number | null>(null);
  const [returnRemark, setReturnRemark] = useState("");
  const [reportProblem, setReportProblem] = useState(false);
  const [problemNote, setProblemNote] = useState("");
  const [uploadKey, setUploadKey] = useState(0);
  const effectivePayload = scannedToken.trim();
  // UIUX-AUDIT-1.0.0 (UX-A, P0): a kit tool needs its component counts, as on /checkout. Without them the
  // server refused every kit checkout or return with a 400 the member could not fix.
  const issueEvidenceId = contact.usableEvidence(issueUploadId);
  const returnEvidenceId = contact.usableEvidence(returnUploadId);
  const kits = useKitChecklist(`/public/${encodeURIComponent(makerspaceSlug)}/tools/checklist`,
    { payload: effectivePayload, phase: mode === "checkout" ? "issue" : "return",
      ...(contact.enabled ? { contact_email: contact.uploadEmail, email_code: contact.code } : {}) },
    Boolean(effectivePayload) && contact.ready,
    (_path, body) => toolChecklistRequest(makerspaceSlug, body, mode === "return", () =>
      publicToolChecklist(makerspaceSlug, body)));
  const kitCounts = kits.components.length ? { kit_checklist: kits.counts } : {};
  const checkout = useMutation({
    mutationFn: () =>
      publicToolCheckout(makerspaceSlug, {
        payload: effectivePayload,
        evidence_id: issueEvidenceId as number,
        ...kitCounts,
        ...contact.body(issueEvidenceId),
      }),
    onSuccess: () => {
      invalidatePublicInventory(queryClient, makerspaceSlug);
      contact.afterHandover();
      // The scan is spent: a second checkout of the same tool must start from a new scan.
      setScannedToken("");
      setIssueEvidenceId(null);
      setUploadKey((key) => key + 1);
    },
  });
  const returnTool = useMutation({
    mutationFn: () =>
      publicToolReturn(makerspaceSlug, {
        payload: effectivePayload,
        evidence_id: returnEvidenceId as number,
        remark: returnRemark.trim(),
        report_problem: reportProblem,
        problem_note: reportProblem ? problemNote.trim() : "",
        ...kitCounts,
        ...contact.body(returnEvidenceId),
      }),
    onSuccess: () => {
      invalidatePublicInventory(queryClient, makerspaceSlug);
      if (makerspaceId) void queryClient.invalidateQueries({ queryKey: ["member", "borrowing-history", makerspaceId] });
      contact.afterHandover();
      setScannedToken("");
      setReturnEvidenceId(null);
      setReturnRemark("");
      setReportProblem(false);
      setProblemNote("");
      setUploadKey((key) => key + 1);
    },
  });
  const checkoutDisabled =
    !effectivePayload ||
    issueEvidenceId === null ||
    !kits.ready ||
    !contact.ready;
  const returnDisabled =
    !effectivePayload ||
    returnEvidenceId === null ||
    !returnRemark.trim() ||
    (reportProblem && !problemNote.trim()) ||
    !kits.ready ||
    !contact.ready;
  const returning = mode === "return";
  // Only the current action's outcome shows: a checkout's result or refusal is not the return's.
  const active = returning ? returnTool : checkout;
  const error = active.error ? eligibilityMessage(active.error) ?? active.error.message : undefined;
  const result = active.data;
  const pending = returning ? returnTool.isPending : checkout.isPending;
  const missing = !effectivePayload ? t`Scan the tool's QR label first.`
    : returning ? (returnEvidenceId === null ? t`Add a return photo.` : !returnRemark.trim() ? t`Add return condition notes.`
      : reportProblem && !problemNote.trim() ? t`Describe the problem for staff.` : "")
      : issueEvidenceId === null ? t`Add a photo of the tool.` : "";
  const kitMissing = !missing && contact.ready && !kits.ready && !kits.error ? kits.loading ? t`Checking the kit…` : t`Count each kit component.` : "";
  const contactMissing = missing || contact.ready ? "" : t`Give your name, phone and email, and type the emailed code.`;

  // Check out and Return are one choice, not two side-by-side forms: side by side they wrapped one
  // word per line in the narrow request column. Both photo steps stay mounted (just hidden) so an
  // uploaded photo survives switching back and forth.
  return (
    <div className="grid min-w-0 gap-4">
      <div>
        <h2 className="title-panel">{borrowOff ? t`Return a tool` : t`Check out or return a tool`}</h2>
        <p className="mt-1 text-sm leading-6 text-muted">
          {borrowOff ? t`Scan the tool's QR label, add a return photo and notes, then confirm.`
            : t`Scan the tool's QR label, add a photo, then confirm.`}</p>
      </div>
      {borrowOff ? null : <div className="[&>[role=radiogroup]]:flex [&>[role=radiogroup]]:w-full [&_[role=radio]]:flex-1">
        <SegmentedControl label={t`Scan action`} value={mode} disabled={pending} options={[{ value: "checkout", label: t`Check out` }, { value: "return", label: t`Return` }]}
          onChange={(value) => { setMode(value as Mode); checkout.reset(); returnTool.reset(); }} />
      </div>}

      {contact.details ? (
        <Step n={1} title={t`Your details (no account needed)`}>
          <ContactFields contact={contact.details} />
        </Step>
      ) : null}

      <Step n={contact.details ? 2 : 1} title={t`Scan the tool's QR`}>
        {scannedToken ? (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-success bg-success-soft px-3 py-1 text-success-ink">
            <span className="inline-flex items-center gap-2 text-sm font-semibold"><CircleCheck aria-hidden="true" size={18} />{t`Tool scanned`}</span>
            <button type="button" className="min-h-11 px-2 text-sm underline underline-offset-4" disabled={pending} onClick={() => setScannedToken("")}>
              {t`Clear scan`}</button>
          </div>
        ) : (
          <div className="grid gap-3">
            <button className="desk-button w-full" type="button" disabled={pending} onClick={() => setScannerOpen(true)}>
              <QrCode aria-hidden="true" size={18} />{t`Scan QR with camera`}</button>
            <ToolCodeEntry onCode={setScannedToken} disabled={pending} />
          </div>
        )}
      </Step>

      <Step n={contact.details ? 3 : 2} title={returning ? t`Return photo and notes` : t`Photo of the tool`}>
        {contact.photoNeeded && !(returning ? returnEvidenceId : issueEvidenceId) ? <p className="text-sm text-muted">{t`Your email changed. Add the photo again.`}</p> : null}
        <div hidden={returning}>
          <PublicEvidenceUpload
            key={`issue-${uploadKey}-${contact.uploadEmail ?? "account"}`}
            slug={makerspaceSlug}
            evidenceType="issue"
            disabled={checkout.isPending}
            contactEmail={contact.uploadEmail}
            onUploaded={(id, grant) => { contact.remember(id, grant); setIssueEvidenceId(id); }}
          />
        </div>
        <div hidden={!returning} className="grid gap-4">
          <PublicEvidenceUpload
            key={`return-${uploadKey}-${contact.uploadEmail ?? "account"}`}
            slug={makerspaceSlug}
            evidenceType="return"
            disabled={returnTool.isPending}
            contactEmail={contact.uploadEmail}
            onUploaded={(id, grant) => { contact.remember(id, grant); setReturnEvidenceId(id); }}
          />
          <label className="grid gap-1">
            <span className="text-sm font-semibold text-ink">{t`Return condition notes`}</span>
            <textarea
              className="desk-input min-h-24 w-full resize-y"
              placeholder={t`Clean, working, all parts back`}
              value={returnRemark}
              onChange={(event) => setReturnRemark(event.target.value)}
            />
          </label>
          <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm text-ink">
            <input
              className="h-5 w-5 shrink-0 accent-brand"
              type="checkbox"
              checked={reportProblem}
              onChange={(event) => setReportProblem(event.target.checked)}
            />
            <span className="min-w-0">{t`Report a problem with this tool`}</span>
          </label>
          {reportProblem ? (
            <label className="grid gap-1">
              <span className="text-sm font-semibold text-ink">{t`What's wrong? (staff will review)`}</span>
              <textarea
                className="desk-input min-h-20 w-full resize-y"
                value={problemNote}
                onChange={(event) => setProblemNote(event.target.value)}
              />
            </label>
          ) : null}
        </div>
        {effectivePayload ? <KitChecklistCapture checklist={kits} /> : null}
      </Step>

      <div className="grid gap-2 border-t border-line pt-4">
        <button
          className="desk-button-brand w-full disabled:cursor-not-allowed"
          disabled={(returning ? returnDisabled : checkoutDisabled) || pending}
          type="button"
          onClick={() => (returning ? returnTool.mutate() : checkout.mutate())}
        >
          {returning ? (returnTool.isPending ? t`Returning...` : t`Return`) : checkout.isPending ? t`Checking out...` : t`Check out`}
        </button>
        {missing || contactMissing || kitMissing ? <p className="text-sm text-muted">{missing || contactMissing || kitMissing}</p> : null}
      </div>
      {error ? (
        <p role="alert" className="break-words rounded-lg border border-danger-line bg-panel px-3 py-2 text-sm text-danger">
          {error}
        </p>
      ) : null}
      {result ? <LoanResult loan={result} /> : null}
      {scannerOpen ? (
        <QrScanner
          onClose={() => setScannerOpen(false)}
          onScan={(scanned) => {
            setScannedToken(scanned);
            setScannerOpen(false);
          }}
        />
      ) : null}
    </div>
  );
}
