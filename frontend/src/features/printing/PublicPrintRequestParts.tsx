import { Trans } from "@lingui/react/macro";
import { ph, plural, t } from "@lingui/core/macro";
import { useState, type ChangeEvent, type Dispatch, type SetStateAction } from "react";

import { EmptyState, ErrorBlock, Field, ListRow, ProgressBar, RelativeTime, StatusPill } from "../../components/ui";
import type { PrintStatus } from "./publicApi";
import { ServiceRequestEta } from "../machine-service/ServiceRequestEta";
import { normalizeServiceStatus, serviceStatusLabel } from "../machine-service/types";
import { LogoLoader } from "../../components/LogoLoader";

export type TextInputProps = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  required?: boolean;
  type?: string;
};

const steps = [
  { key: "pending", label: t`Requested` },
  { key: "accepted", label: t`Accepted` },
  { key: "in_progress", label: t`Printing` },
  { key: "completed", label: t`Ready to collect` },
  { key: "collected", label: t`Collected` },
];

export function TextInput({
  label,
  value,
  onChange,
  required = false,
  type = "text",
}: TextInputProps) {
  return <Field label={label}><input className="desk-input w-full" required={required} type={type} value={value} onChange={event => onChange(event.target.value)} /></Field>;
}

export function TextArea({
  label,
  value,
  onChange,
}: TextInputProps) {
  return <Field label={label}><textarea className="desk-input min-h-24 w-full" value={value} onChange={event => onChange(event.target.value)} /></Field>;
}

export function FilePicker({
  label,
  accept,
  files,
  setFiles, validate,
}: {
  label: string;
  accept: string;
  files: File[];
  setFiles: Dispatch<SetStateAction<File[]>>;
  validate?: (file: File) => string;
}) {
  const [error, setError] = useState("");
  function addFiles(event: ChangeEvent<HTMLInputElement>) {
    const selected = Array.from(event.target.files ?? []);
    setError(selected.map(file => validate?.(file)).find(Boolean) ?? "");
    setFiles((current) => [...current, ...selected.filter(file => !validate?.(file))]);
    event.target.value = "";
  }

  return <div className="grid gap-3">
    <Field label={label} className="rounded-xl border border-dashed border-outline p-4">
      <input accept={accept} className="desk-input w-full" multiple type="file" onChange={addFiles} />
    </Field>
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
    {files.length ? <ul className="grid gap-3">{files.map((file, index) => <li key={`${file.name}-${file.lastModified}-${index}`}>
      <ListRow title={file.name} right={<button className="desk-button-ghost text-danger" type="button"
        onClick={() => setFiles(current => current.filter((_, fileIndex) => fileIndex !== index))}>{t`Remove`}</button>} />
    </li>)}</ul> : <EmptyState message={t`No files added yet. Choose your print files above.`} />}
  </div>;
}

function queuePositionDetail(status: PrintStatus): string {
  const approvedAhead = status.queue_approved_ahead ?? 0;
  const awaitingReviewAhead = status.queue_awaiting_review_ahead ?? 0;
  const current = normalizeServiceStatus(status.status);
  // Only an approved job can be "next"; a pending one is still waiting for review.
  if (current === "accepted" && approvedAhead === 0) return t`You're next among approved jobs`;
  if (current === "pending" && approvedAhead === 0 && awaitingReviewAhead === 0) return t`Awaiting review`;
  return [
    plural(approvedAhead, { one: "# approved job ahead", other: "# approved jobs ahead" }),
    t`${awaitingReviewAhead} awaiting review`,
  ].join(" / ");
}

export function StatusStepper({ status }: { status: PrintStatus }) {
  const current = normalizeServiceStatus(status.status);
  // A job waiting on the member (changes asked for, quote to approve) is still before "Accepted".
  const currentIndex = steps.findIndex(step => step.key === (current === "changes_requested" || current === "quoted" ? "pending" : current));
  if (current === "cancelled") return <div className="grid justify-items-start gap-2">
    <StatusPill tone="neutral" label={t`${ph({ title: status.title })} was cancelled.`} />
    <p className="text-sm text-muted">{t`If you had already paid for it, the space will review your refund.`}</p>
  </div>;
  if (current === "uncollected") return <StatusPill tone="neutral" label={t`${ph({ title: status.title })} wasn't collected within 14 days.`} />;
  if (current === "rejected" || current === "failed") return <StatusPill tone="danger" label={current === "rejected" ? t`${ph({ title: status.title })} was not approved.` : t`${ph({ title: status.title })} failed.`} />;
  return <div className="grid gap-4">
    <ProgressBar value={Math.max(0, currentIndex) / (steps.length - 1)} label={t`Print progress`} />
    <ol className="grid gap-2">{steps.map((step, index) => <li key={step.key} aria-current={index === currentIndex ? "step" : undefined}>
      <StatusPill label={step.label} tone={index < currentIndex ? "success" : index === currentIndex ? "accent" : "neutral"} />
    </li>)}</ol>
    {status.queue_position != null ? <ListRow title={`#${status.queue_position} in the queue`} meta={queuePositionDetail(status)} /> : null}
    <ServiceRequestEta eta={status.eta} status={current} showLine={false} />
    <p className="text-sm text-muted">{t`Current status: `}<span className="font-semibold text-ink">{serviceStatusLabel(current)}</span></p>
  </div>;
}

export function StatusResult({ isPending, error, status, onRetry }: {
  isPending: boolean; error: Error | null; status?: PrintStatus; onRetry?: () => void;
}) {
  if (isPending) return <LogoLoader label={t`Loading print status`} size={48} className="min-h-60 py-3" />;
  if (error) return <ErrorBlock error={new Error(error.message || t`Couldn't load your print status. Try again.`)} onRetry={onRetry} />;
  return status ? <div className="grid gap-5"><div><h3 className="title-section break-words">{status.title}</h3>
    <p className="mt-1 text-sm text-muted"><Trans>Created <RelativeTime date={status.created_at} inline /></Trans></p></div><StatusStepper status={status} /></div> : null;
}
