import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { Paperclip, X } from "lucide-react";
import { StructuredApiError } from "../../lib/api/errors";
import { formatNumber } from "../../lib/format";
import type { CompoundInputProps, FileReference } from "./types";

// Adapters use this for messages that are safe to show to the person uploading.
export class FormUploadError extends Error {}

export type UploadFormFiles = (question: CompoundInputProps["question"], files: File[]) => Promise<FileReference[]>;
export function FileInput({ question: q, value, onChange, invalid, describedBy, upload, openFile }: CompoundInputProps & { upload?: UploadFormFiles; openFile?: (reference: FileReference) => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(false);
  const active = useRef(true);
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);
  const references = Array.isArray(value) ? value as FileReference[] : [];
  const config = q.file;
  const types = config?.mime_types ?? ["application/pdf", "image/jpeg", "image/png", "image/heic", "image/heif"];
  const extensions: Record<string, string[]> = { "application/pdf": [".pdf"], "image/jpeg": [".jpg", ".jpeg"],
    "image/png": [".png"], "image/heic": [".heic", ".heif"], "image/heif": [".heif"] };
  const accept = [...new Set(types.flatMap(type => [type, ...(extensions[type] ?? [])]))].join(",");
  return <div className="grid min-w-0 grid-cols-1 gap-2" aria-busy={busy}>
    <label className="grid min-w-0 grid-cols-1 gap-1 text-sm">{q.label}
      <input className="desk-input w-full min-w-0" type="file" aria-label={t`${ph({ label: q.label })} files`} accept={accept || undefined} multiple={(config?.max_files ?? 1) > 1} disabled={!upload || busy || references.length >= (config?.max_files ?? 1)}
        required={q.required && !references.length} aria-invalid={invalid || Boolean(error) || undefined} aria-describedby={`${describedBy ?? ""} file-${q.id}-status`.trim()}
        onChange={async e => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = "";
          if (!files.length || !upload || !config || pending.current) return;
          if (files.length + references.length > config.max_files || files.some(file => file.size > config.max_bytes_each || !file.size)) {
            const maxSize = formatNumber(config.max_bytes_each / 1024 ** 2, { maximumSignificantDigits: 3 });
            setError(t`Choose up to ${ph({ maxFiles: config.max_files })} nonempty files, each at most ${maxSize} MB.`); return;
          }
          setError(""); setBusy(true); pending.current = true;
          try {
            const ready = await upload(q, files);
            if (ready.length !== files.length || ready.some(ref => !Number.isSafeInteger(ref.asset_id) || ref.asset_id < 1 || !Number.isSafeInteger(ref.generation) || ref.generation < 1 || !/^[a-f0-9]{64}$/.test(ref.sha256))
                || new Set([...references, ...ready].map(ref => ref.asset_id)).size !== references.length + ready.length) {
              if (active.current) setError(t`The upload did not return a valid file reference.`);
              return;
            }
            if (active.current) onChange([...references, ...ready]);
          } catch (failure) {
            if (active.current) setError(failure instanceof StructuredApiError ? failure.detail ?? failure.message
              : failure instanceof FormUploadError ? failure.message : t`Couldn’t upload the files. Choose them again to retry.`);
          }
          finally { pending.current = false; if (active.current) setBusy(false); }
        }} />
    </label>
    <p id={`file-${q.id}-status`} role="status" className="text-sm text-muted">{busy ? t`Uploading and checking files…` : upload ? t`${ph({ referencesCount: references.length })} of ${ph({ maxFiles: config?.max_files ?? 1 })} files attached.` : t`File upload is unavailable in this form context.`}</p>
    {references.map((ref, index) => {
      const name = ref.filename || t`File ${ph({ number: index + 1 })}`;
      return <div key={ref.asset_id} className="flex items-center gap-2 text-sm"><Paperclip size={20} aria-hidden="true" /><span className="break-all">{name}</span>{openFile ? <button type="button" className="desk-button" aria-label={t`Open ${name}`} disabled={busy} onClick={() => { setError(""); openFile(ref).catch(() => { if (active.current) setError(t`Couldn’t open the file. Try again.`); }); }}>{t`Open`}</button> : null}<button type="button" className="desk-button" disabled={busy} aria-label={t`Remove ${name}`} onClick={() => onChange(references.filter(item => item.asset_id !== ref.asset_id))}><X size={20} aria-hidden="true" /></button></div>;
    })}
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
  </div>;
}
