import { t } from "@lingui/core/macro";
import { useId } from "react";
import { StatusPill as Pill } from "../../components/ui";

import { StructuredApiError } from "../../lib/api";
import { useCopyText } from "../../lib/useCopyText";
import type { ReceiptEnvelope } from "./tenantMigrationApi";

function flatten(value: unknown): string[] {
  if (typeof value === "string") return value.trim() ? [value.trim()] : [];
  if (Array.isArray(value)) return value.flatMap(flatten);
  if (value && typeof value === "object") return Object.values(value).flatMap(flatten);
  return [];
}

export function migrationError(error: unknown, field?: string) {
  if (!(error instanceof StructuredApiError)) {
    return error instanceof Error ? error.message : t`The space move request failed.`;
  }
  // Field names do not survive StructuredApiError.message: it deliberately flattens
  // Object.values(body). Boundary errors therefore have to be read from body[field].
  const fieldMessages = field ? flatten(error.body[field]) : [];
  const detail = typeof error.body.detail === "string" ? error.body.detail : error.detail;
  return fieldMessages[0] ?? detail ?? error.message;
}

export function ErrorText({ error, field }: { error: unknown; field?: string }) {
  if (!error) return null;
  return <p className="mt-2 text-sm text-danger" role="alert">{migrationError(error, field)}</p>;
}

export function StatusPill({ children, tone = "neutral" }: {
  children: string;
  tone?: "neutral" | "success" | "danger" | "warn";
}) {
  const labels: Record<string, string> = {
    pending: t`Pending`, running: t`Running`, available: t`Available`, failed: t`Failed`,
    uploading: t`Uploading`, staged: t`Staged`, verified: t`Verified`, ready: t`Ready`,
    awaiting_identity: t`Awaiting identity decisions`, completed: t`Completed`, abandoned: t`Abandoned`,
    importing: t`Importing`, materializing: t`Importing`, finalizing: t`Finalizing`,
    active: t`Active`, aborted: t`Aborted`, migrated_out: t`Migrated out`,
    quiesced: t`Quiesced`, detached: t`Detached`, expired: t`Expired`,
  };
  return <Pill tone={tone} label={labels[children.toLowerCase()] ?? t`Unknown status`} />;
}

export function parseReceipt(value: string): ReceiptEnvelope | null {
  try {
    const parsed = JSON.parse(value) as Partial<ReceiptEnvelope>;
    if (!parsed.payload || typeof parsed.payload !== "object" || Array.isArray(parsed.payload) ||
        typeof parsed.signer_fingerprint !== "string" || typeof parsed.signature !== "string") {
      return null;
    }
    return parsed as ReceiptEnvelope;
  } catch {
    return null;
  }
}

/** A signed receipt is the only proof the other server accepts, so it can be copied and kept as a file (screens-01b F1). */
export function ReceiptOutput({ label, receipt, fileName = "switch-over-receipt.json" }: { label: string; receipt?: ReceiptEnvelope; fileName?: string }) {
  const id = useId();
  const clip = useCopyText(t`Couldn't copy. Select the receipt above and copy it yourself.`);
  if (!receipt) return null;
  const text = JSON.stringify(receipt, null, 2);
  return (
    <div className="mt-3">
      <label className="text-sm font-semibold text-ink" htmlFor={id}>{label}</label>
      <textarea
        id={id}
        className="desk-input mt-1 min-h-32 w-full code-text text-base md:text-xs"
        readOnly
        value={text}
      />
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button className="desk-button" type="button" onClick={() => { void clip.copy(text); }}>{t`Copy receipt`}</button>
        <button className="desk-button" type="button" onClick={() => downloadText(text, fileName)}>{t`Download receipt`}</button>
        {clip.message ? <p role={clip.role} className={`text-sm ${clip.status === "failed" ? "text-danger" : "text-success-ink"}`}>{clip.message}</p> : null}
      </div>
    </div>
  );
}

export function AbortReceiptOutput({ receipt, jobId }: { receipt?: ReceiptEnvelope; jobId: string }) {
  return <ReceiptOutput label={t`Abort receipt: take it to the old server`} receipt={receipt} fileName={`target-abort-receipt-${jobId}.json`} />;
}

/** The old server asks for the receipt in the words the new server's screen uses (backend-B07-r3 F3). */
export const abortReceiptWords = () => ({
  label: t`Paste the abort receipt from the new server. You get it there with Stop the import for good.`,
  consequence: t`Only after the import was stopped for good on the new server. The space opens here again as it was when it moved.`,
  missing: t`Paste the abort receipt from the new server first.`,
});

function downloadText(text: string, fileName: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function openDownload(url: string) {
  const link = document.createElement("a");
  link.href = url;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
}
