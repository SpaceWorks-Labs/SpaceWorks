import { t } from "@lingui/core/macro";
import { SiteFooter } from "../../components/SiteFooter";
import { MakerspaceBrand } from "../../components/MakerspaceBrand";
import { FlowLayout } from "../../components/layouts";
import { KitChecklistCapture, useKitChecklist, toolChecklistRequest, type KitPreview } from "./KitChecklist";
import { tenantPublicRequest } from "../../lib/api";
import { sessionUnknownState, useSessionCheck } from "../auth/sessionCheck";
import { useTenantBranding } from "../../lib/useTenantBranding";
import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { SegmentedControl } from "../../components/ui";
import QrScanner from "../../components/ui/QrScanner";
import { featureEnabled } from "../../lib/features";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { formatSlug } from "./PublicInventoryParts";
import { PublicEvidenceUpload } from "./PublicEvidenceUpload";
import { checkoutTool, returnTool } from "./selfCheckoutApi";
import { ResultCard } from "./PublicToolResultCard";
import { ToolCodeEntry } from "./ToolCodeEntry";
import { invalidatePublicInventory } from "../staff/queryInvalidation";
import { useTenantBootstrap } from "./usePublicInventory";
import { ContactFields } from "./ContactFields";
import { useToolContact } from "./useToolContact";
import { isRetryable } from "../../lib/api/errors";
import { eligibilityMessage, refusalCode } from "../../lib/eligibilityCopy";
import { getSessionOwner } from "../../lib/api/sessionTokens";
import { useOutstandingSelfCheckout } from "../members/borrowingHistoryApi";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Mode = "checkout" | "return";

type MutationInput = {
  payload: string;
};

export function PublicSelfCheckoutPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { slug } = useParams();
  const tenant = useTenant();
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug ?? "";
  const tenantPath = useTenantPath(makerspaceSlug);
  const [search] = useSearchParams();
  const [chosenMode, setMode] = useState<Mode>(() => search.get("mode") === "return" ? "return" : "checkout");
  const [issueUploadId, setIssueEvidenceId] = useState<number | null>(null);
  const [returnUploadId, setReturnEvidenceId] = useState<number | null>(null);
  const [returnRemark, setReturnRemark] = useState("");
  const [reportProblem, setReportProblem] = useState(false);
  const [problemNote, setProblemNote] = useState("");
  const [uploadKey, setUploadKey] = useState(0);
  const [scannerOpen, setScannerOpen] = useState(false);
  const [scannedPayload, setScannedPayload] = useState("");
  const bootstrapQuery = useTenantBootstrap(makerspaceSlug, tenant.mode === "central");
  const bootstrap = tenant.mode === "single" ? tenant.bootstrap : bootstrapQuery.data;
  // No member accounts: everyone borrows with a confirmed contact (#91), and the kit preview
  // is keyed to that confirmed email instead of a session (#104): it checks the code, the
  // checkout spends it.
  const contact = useToolContact(makerspaceSlug, bootstrap?.makerspace.request_access === "contact");

  const brandStyle = useTenantBranding(bootstrap);
  const features = tenant.mode === "single" ? tenant.bootstrap?.features ?? [] : bootstrap?.features ?? [];
  const displayName =
    bootstrap?.branding.display_name ||
    bootstrap?.makerspace.name ||
    formatSlug(makerspaceSlug) ||
    t`Makerspace`;
  const enabled = featureEnabled(features, "inventory.self_checkout");
  const contactAccess = bootstrap?.makerspace.request_access === "contact";
  // Taking a tool without an account has its own switch (#95); giving one back never does.
  const contactBorrowOff = contactAccess && !featureEnabled(features, "inventory.contact_self_checkout");
  const borrowOff = !enabled || contactBorrowOff || search.get("mode") === "return";
  const mode: Mode = borrowOff ? "return" : chosenMode;
  // With member accounts every handover needs a signed-in account: restore it once, and
  // ask a signed-out visitor to sign in before they photograph anything.
  const accountAccess = Boolean(bootstrap) && !contactAccess;
  const [session, setSession] = useSessionCheck(undefined, { enabled: accountAccess, keepToken: true });
  const signedOut = accountAccess && session === "out";
  const lookupOutstanding = !enabled && accountAccess && session === "in";
  const outstanding = useOutstandingSelfCheckout(bootstrap?.makerspace.id, getSessionOwner("person"), lookupOutstanding);
  const noOutstanding = lookupOutstanding && outstanding.isSuccess && outstanding.data === false;
  const issueEvidenceId = contact.usableEvidence(issueUploadId);
  const returnEvidenceId = contact.usableEvidence(returnUploadId);
  const kits = useKitChecklist(`/public/${encodeURIComponent(makerspaceSlug)}/tools/checklist`,
    { payload: scannedPayload, phase: mode === "checkout" ? "issue" : "return",
      ...(contact.enabled ? { contact_email: contact.uploadEmail, email_code: contact.code } : {}) },
    Boolean(scannedPayload) && contact.ready,
    (path, body) => toolChecklistRequest(makerspaceSlug, body, mode === "return", () =>
      tenantPublicRequest<KitPreview>(makerspaceSlug, path, { method: "POST", body: JSON.stringify(body) })));

  const loanMutation = useMutation({
    mutationFn: ({ payload }: MutationInput) =>
      mode === "checkout"
        ? checkoutTool(makerspaceSlug, {
            payload,
            evidence_id: issueEvidenceId as number,
            kit_checklist: kits.counts,
            ...contact.body(issueEvidenceId),
          })
        : returnTool(makerspaceSlug, {
            payload,
            evidence_id: returnEvidenceId as number,
            remark: returnRemark.trim(),
            ...(reportProblem ? { report_problem: true, problem_note: problemNote.trim() } : {}),
            kit_checklist: kits.counts,
            ...contact.body(returnEvidenceId),
          }),
    onSuccess: () => {
      contact.afterHandover();
      setScannedPayload("");
      invalidatePublicInventory(queryClient, makerspaceSlug);
      void queryClient.invalidateQueries({ queryKey: ["member", "borrowing-history", bootstrap?.makerspace.id] });
      if (mode === "checkout") {
        setIssueEvidenceId(null);
      } else {
        setReturnEvidenceId(null);
        setReturnRemark("");
        setReportProblem(false);
        setProblemNote("");
      }
      setUploadKey((key) => key + 1);
    },
  });
  const { mutate: runLoan } = loanMutation;
  const needsProblemNote = mode === "return" && reportProblem && !problemNote.trim();
  const canScan = contact.ready && !needsProblemNote && (
    mode === "checkout"
      ? issueEvidenceId !== null
      : returnEvidenceId !== null &&
        returnRemark.trim().length > 0);

  function scanTool(payload: string) {
    if (!canScan || loanMutation.isPending) {
      return;
    }
    setScannerOpen(false);
    setScannedPayload(payload);
  }

  useEffect(() => {
    if (scannedPayload && canScan && !loanMutation.isPending && kits.ready && !kits.components.length) {
      const payload = scannedPayload;
      setScannedPayload("");
      runLoan({ payload });
    }
  }, [scannedPayload, canScan, loanMutation.isPending, kits.ready, kits.components.length, runLoan]);

  const kitFailed = Boolean(scannedPayload && kits.error);
  const phase = !canScan ? "photo" : scannedPayload && kits.components.length ? "kit" : "scan";
  const accessFailure = bootstrapQuery.isError ? bootstrapQuery : lookupOutstanding && outstanding.isError ? outstanding : null;
  const state = bootstrapQuery.isLoading || (lookupOutstanding && outstanding.isLoading) || (accountAccess && session === "checking")
    ? { status: "loading" as const }
    : accessFailure
      ? { status: "error" as const, error: isRetryable(accessFailure.error) ? t`Couldn't load checkout access. Try again.`
        : accessFailure.error instanceof Error ? accessFailure.error.message : t`This content is no longer available for your access.`,
        onRetry: isRetryable(accessFailure.error) ? () => { void accessFailure.refetch(); } : undefined }
      : accountAccess && session === "unknown" ? sessionUnknownState(() => setSession("checking"))
      : { status: "ready" as const };
  return <div style={brandStyle}>
    <FlowLayout title={t`Borrow or return a tool`} subject={displayName} state={state} compact
      isEmpty={noOutstanding || signedOut} empty={noOutstanding ? { message: t`Self-checkout isn't on at ${displayName}.`, action: { label: t`Back to inventory`, href: tenantPath("inventory") } }
        : { message: t`Sign in to your account at ${displayName} to borrow or return a tool here.`, action: { label: t`Sign in`, href: `${tenantPath("member")}?next=${encodeURIComponent(`${tenantPath("checkout")}${mode === "return" ? "?mode=return" : ""}`)}` } }}
      current={phase} steps={[
        { key: "photo", label: mode === "return" ? t`Photo and condition notes` : t`Photo`, state: phase === "photo" ? "current" : "done", required: true },
        { key: "scan", label: t`Scan the tool`, state: phase === "scan" ? "current" : phase === "kit" ? "done" : "todo", required: true },
        ...(kits.components.length ? [{ key: "kit", label: t`Check the kit`, state: phase === "kit" ? "current" as const : "todo" as const, required: true }] : []),
      ]}
      onCancel={() => navigate(tenantPath("inventory"))}
      // UIUX-AUDIT-1.0.0 (UX-A): a refused or failed kit preview (wrong QR, not borrowable, outage) offers a new scan
      // instead of a disabled button that only a reload could clear; the refusal reads in member words.
      footer={{ next: { label: kitFailed ? t`Scan again` : scannedPayload && kits.components.length ? (mode === "checkout" ? t`Confirm checkout` : t`Confirm return`) : t`Scan QR`,
        pending: loanMutation.isPending, disabled: !canScan || (Boolean(scannedPayload) && !kits.ready && !kitFailed),
        disabledReason: canScan ? t`Checking the kit…` : needsProblemNote ? t`Describe the problem for staff.` : mode === "return" ? t`Upload a return photo and add condition notes before scanning.` : t`Upload a photo of the tool before scanning.`,
        onClick: () => kitFailed ? (setScannedPayload(""), setScannerOpen(true)) : scannedPayload && kits.components.length ? loanMutation.mutate({ payload: scannedPayload }) : setScannerOpen(true) } }}
      error={loanMutation.isError ? { size: "panel", tone: "danger", lead: t`Couldn't complete this handover.`, body: eligibilityMessage(loanMutation.error) ?? loanMutation.error.message,
        action: refusalCode(loanMutation.error) === "waiver_acceptance_required" ? { label: t`Read the waiver`, href: `${tenantPath("member")}#current-waiver` } : undefined } : undefined}
      result={loanMutation.isSuccess ? { tone: "success", title: mode === "checkout" ? t`You've got it.` : t`Returned. Thanks!`, summary: <ResultCard result={loanMutation.data} />,
        next: { label: mode === "checkout" ? t`Borrow another` : t`Return another`, onClick: () => loanMutation.reset() } } : undefined}
      work={<fieldset disabled={loanMutation.isPending} className="grid min-w-0 gap-5"><MakerspaceBrand name={displayName} logoUrl={bootstrap?.makerspace.logo_url} fallback="logo" />
        {borrowOff ? (!enabled || contactBorrowOff ? <LiveStatus className="text-sm text-muted">{enabled
          ? t`Borrowing without an account is switched off here, so ask at the front desk to borrow. You can still return a tool.`
          : t`Self-checkout is switched off. You can still return a tool.`}</LiveStatus> : null)
          : <div className="[&>[role=radiogroup]]:flex [&>[role=radiogroup]]:w-full [&_[role=radio]]:flex-1"><SegmentedControl label={t`Checkout mode`} value={mode} options={[{ value: "checkout", label: t`Borrow` }, { value: "return", label: t`Return` }]} onChange={value => { setMode(value as Mode); setScannedPayload(""); }} /></div>}
        {contact.details ? <ContactFields contact={contact.details} /> : null}
        <p className="text-sm text-muted">{mode === "checkout" ? t`Take a photo of the tool, then scan its QR label.` : t`Take a return photo and describe its condition, then scan its QR label.`}</p>
        {contact.photoNeeded && !(mode === "checkout" ? issueEvidenceId : returnEvidenceId) ? <p className="text-sm text-muted">{t`Your email changed. Add the photo again.`}</p> : null}
        {mode === "checkout" ? <PublicEvidenceUpload key={`issue-${uploadKey}-${contact.uploadEmail ?? "account"}`} slug={makerspaceSlug} evidenceType="issue" disabled={loanMutation.isPending} contactEmail={contact.uploadEmail} contactCode={contact.code} onUploaded={(id, grant) => { contact.remember(id, grant); setIssueEvidenceId(id); }} />
          : <><PublicEvidenceUpload key={`return-${uploadKey}-${contact.uploadEmail ?? "account"}`} slug={makerspaceSlug} evidenceType="return" disabled={loanMutation.isPending} contactEmail={contact.uploadEmail} contactCode={contact.code} onUploaded={(id, grant) => { contact.remember(id, grant); setReturnEvidenceId(id); }} />
            <label className="grid gap-2 text-sm font-semibold">{t`Return condition notes`}<textarea className="desk-input min-h-24 w-full resize-y font-normal" required value={returnRemark} onChange={event => setReturnRemark(event.target.value)} /></label>
            <label className="flex min-h-11 cursor-pointer items-center gap-3 text-sm">
              <input type="checkbox" className="h-5 w-5 shrink-0 accent-brand" checked={reportProblem}
                onChange={event => setReportProblem(event.target.checked)} />
              {t`Report a problem with this tool`}
            </label>
            {reportProblem ? <label className="grid gap-2 text-sm font-semibold">
              {t`What's wrong? (staff will review)`}
              <textarea className="desk-input min-h-20 w-full resize-y font-normal" required maxLength={2000}
                value={problemNote} onChange={event => setProblemNote(event.target.value)} />
            </label> : null}</>}
        {canScan && !scannedPayload ? <ToolCodeEntry onCode={scanTool} disabled={loanMutation.isPending} /> : null}
        <KitChecklistCapture checklist={kits} />
      </fieldset>} />
    {scannerOpen ? <QrScanner feedback={null} onClose={() => setScannerOpen(false)} onScan={scanTool} /> : null}
    <SiteFooter branding={bootstrap?.branding} />
  </div>;
}
