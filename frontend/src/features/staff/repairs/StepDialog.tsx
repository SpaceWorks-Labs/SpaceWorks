import { ph, t } from "@lingui/core/macro";
import { useContext, useRef, useState, type ReactNode } from "react";
import { knownZone, typedInstant } from "../../../lib/format";
import { StaffListContext } from "../StaffListContext";

import { Modal } from "../../../components/ui";
import { uploadIssuePhoto } from "./repairsApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { DateBox } from "../../../components/ui/DateBox";
import { LiveStatus } from "../../../components/ui/LiveStatus";

export type StepField = {
  name: string; label: string; kind: "text" | "textarea" | "number" | "date" | "datetime" | "select" | "photos" | "checkbox";
  required?: boolean; options?: { value: string; label: string }[]; hint?: string; initial?: string;
};

const MAX_PHOTOS = 6;
/** An upload grant lives one hour on the server; an older one is uploaded again instead of being refused for good. */
const REUSE_MS = 50 * 60 * 1000;

/**
 * One small form per repair step. Each step names its fields; the dialog collects them,
 * uploads photos to their staging presigns first, and hands a plain body to `onSubmit`.
 * It replaces a dozen near-identical modal forms with one tested shape.
 */
export function StepDialog({ title, submitLabel, fields, makerspaceId, pending, error, onSubmit, onClose, note, notice }: {
  title: string; submitLabel: string; fields: StepField[]; makerspaceId: number; pending: boolean; error?: string;
  onSubmit: (body: Record<string, unknown>) => void; onClose: () => void; note?: string; notice?: ReactNode;
}) {
  const [values, setValues] = useState<Record<string, string>>(
    Object.fromEntries(fields.map(field => [field.name, field.initial ?? ""])));
  // The list may arrive after the form opened: a select holds the choice it shows, and nothing typed is lost.
  const held = (field: StepField) => {
    const value = values[field.name] ?? "";
    return field.kind !== "select" || field.options?.some(option => option.value === value) ? value : field.options?.[0]?.value ?? "";
  };
  const [files, setFiles] = useState<File[]>([]);
  // UX-B: a failed upload is an error to retry, never a state that keeps the submit disabled forever.
  // A photo already stored is sent again by its key when the save is retried, never uploaded twice.
  const stored = useRef(new Map<File, { token: string; at: number }>());
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const missing = fields.some(field => field.required && field.kind !== "photos" && !held(field).trim());
  const set = (name: string, value: string) => setValues(current => ({ ...current, [name]: value }));
  const busy = pending || uploading;
  // A step's time is a time of the space (decision 2306, space-clock-r3 F6).
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  async function upload(file: File) {
    const kept = stored.current.get(file);
    if (kept && Date.now() - kept.at < REUSE_MS) return kept.token;
    const token = await uploadIssuePhoto(makerspaceId, file);
    stored.current.set(file, { token, at: Date.now() });
    return token;
  }
  async function submit() {
    const body: Record<string, unknown> = {};
    for (const field of fields) {
      const value = held(field);
      if (field.kind === "photos") continue;
      if (field.kind === "checkbox") body[field.name] = value === "true";
      else if (field.kind === "number") body[field.name] = value === "" ? null : Number(value);
      else if (field.kind === "datetime") body[field.name] = typedInstant(value, spaceZone);
      else if (field.kind === "date") body[field.name] = value || null;
      else body[field.name] = value.trim();
    }
    if (fields.some(field => field.kind === "photos")) {
      setUploadError("");
      setUploading(true);
      try {
        body.photos = await Promise.all(files.slice(0, MAX_PHOTOS).map(upload));
      } catch (problem) {
        setUploadError(problem instanceof Error ? problem.message : t`A photo could not be uploaded.`);
        return;
      } finally { setUploading(false); }
    }
    onSubmit(body);
  }
  return <Modal open title={title} onClose={onClose} busy={busy}>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); if (!missing && !busy) void submit(); }}>
      {fields.map(field => <FieldInput key={field.name} field={field} value={held(field)} set={set} onFiles={next => { setFiles(next); setUploadError(""); }} />)}
      {files.length > MAX_PHOTOS ? <p role="alert" className="text-sm text-danger">{t`You chose ${ph({ chosen: files.length })} photos. Only the first ${ph({ limit: MAX_PHOTOS })} are attached; add the rest in another step.`}</p> : null}
      {note ? <p className="text-sm text-muted">{note}</p> : null}
      {notice}
      {uploading ? <LiveStatus className="text-sm text-muted">{t`Uploading photos…`}</LiveStatus> : null}
      {uploadError ? <p role="alert" className="text-sm text-danger">{uploadError}</p> : null}
      {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        <button type="button" className="desk-button-ghost" disabled={busy} onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-primary" disabled={missing || busy}>{pending ? <><BoxArt size={16} mono />{t`Saving…`}</> : submitLabel}</button>
      </div>
    </form>
  </Modal>;
}

function FieldInput({ field, value, set, onFiles }: { field: StepField; value: string; set: (name: string, value: string) => void;
  onFiles: (files: File[]) => void }) {
  const hint = field.hint ? <span className="text-sm font-normal normal-case tracking-normal text-muted">{field.hint}</span> : null;
  if (field.kind === "checkbox") return <label className="flex min-h-11 items-center gap-2 text-sm">
    <input type="checkbox" checked={value === "true"} onChange={event => set(field.name, String(event.target.checked))} />{field.label}</label>;
  if (field.kind === "photos") return <label className="eyebrow grid gap-1">{field.label}
    <input className="desk-input" type="file" accept="image/jpeg,image/png,image/webp" multiple
      onChange={event => onFiles(Array.from(event.target.files ?? []))} />{hint}</label>;
  if (field.kind === "select") return <label className="eyebrow grid gap-1">{field.label}
    <select className="desk-input" value={value} onChange={event => set(field.name, event.target.value)}>
      {field.options?.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}</select>{hint}</label>;
  if (field.kind === "textarea") return <label className="eyebrow grid gap-1">{field.label}
    <textarea className="desk-input min-h-24" value={value} onChange={event => set(field.name, event.target.value)} />{hint}</label>;
  if (field.kind === "date" || field.kind === "datetime") return <label className="eyebrow grid gap-1">{field.label}
    <DateBox className="desk-input w-full min-w-0" type={field.kind === "date" ? "date" : "datetime-local"} value={value}
      onChange={event => set(field.name, event.target.value)} />{hint}</label>;
  return <label className="eyebrow grid gap-1">{field.label}
    <input className="desk-input w-full min-w-0" type={field.kind} min={field.kind === "number" ? "0" : undefined}
      step={field.kind === "number" ? "0.01" : undefined} value={value} onChange={event => set(field.name, event.target.value)} />{hint}</label>;
}
