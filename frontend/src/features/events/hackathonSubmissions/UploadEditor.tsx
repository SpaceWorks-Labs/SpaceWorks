import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { Pause } from "lucide-react";
import { ActionControl, Field } from "../../../components/ui";
import { ProjectUploadError, uploadProjectFile } from "./upload";
import type { Asset, SubmissionScope } from "./types";

export type UploadGroup = { group: string; label: string; extensions: readonly string[] };

export function UploadEditor({ scope, allowedOrigins, options, onUploaded, disabled, onPendingChange }: {
  scope: SubmissionScope; allowedOrigins: readonly string[]; options: readonly UploadGroup[];
  onUploaded: (asset: Asset) => void; disabled?: boolean; onPendingChange?: (pending: boolean) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [group, setGroup] = useState("");
  const [progress, setProgress] = useState(0);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [paused, setPaused] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => { onPendingChange?.(pending); return () => onPendingChange?.(false); }, [pending, onPendingChange]);
  async function upload() {
    if (!file || !group || controller.current) return;
    const uploadController = new AbortController();
    setError(""); setPaused(false); setProgress(0); setPending(true); controller.current = uploadController;
    try {
      const asset = await uploadProjectFile({ file, scope, spec: { group, subtype: "auto" }, allowedOrigins,
        signal: uploadController.signal, progress: setProgress });
      onUploaded(asset); setFile(null); setProgress(0);
      if (input.current) input.current.value = "";
    } catch (failure) {
      if (uploadController.signal.aborted) setPaused(true);
      else setError(failure instanceof ProjectUploadError ? failure.message : t`Upload interrupted. Select the same file to resume.`);
    } finally { controller.current = null; setPending(false); }
  }
  return <fieldset disabled={disabled} className="grid gap-4">
    <legend className="text-lg font-semibold text-ink">{t`Upload maker files`}</legend>
    <p className="text-sm text-muted">{t`Upload CAD, PCB, firmware, fabrication files, images, a deck or video. Files are checked before they can be submitted.`}</p>
    <Field label={t`Project file`} error={error || undefined}><input ref={input} disabled={pending} type="file" className="desk-input min-h-11"
      accept={[...new Set(options.flatMap(format => format.extensions.map(extension => `.${extension}`)))].join(",")}
      onChange={event => {
        const selected = event.target.files?.[0] ?? null;
        setFile(selected); setPaused(false); setError("");
        const matches = options.filter(format => format.extensions.some(extension => selected?.name.toLowerCase().endsWith(`.${extension}`)));
        setGroup(matches.length === 1 ? matches[0].group : "");
      }} /></Field>
    <Field label={t`File category`}><select disabled={pending} value={group} className="desk-input min-h-11"
      onChange={event => setGroup(event.target.value)}><option value="">{t`Choose a category`}</option>{options.map(format => (
        <option key={format.group} value={format.group}>{format.label}</option>))}</select></Field>
    {pending ? <progress aria-label={t`Upload progress`} value={progress} max={file?.size || 1} /> : null}
    <p role="status" className="text-sm text-muted">{paused ? t`Upload paused. Select the same file to resume.` : pending ? t`Uploading file…` : ""}</p>
    <ActionControl primary action={{ label: t`Upload file`, disabled: !file || !group, pending,
      onClick: () => void upload() }} />
    {pending ? <button type="button" className="desk-button min-h-11 gap-2" onClick={() => controller.current?.abort()}>
      <Pause aria-hidden size={20} />{t`Pause upload`}</button> : null}
  </fieldset>;
}
