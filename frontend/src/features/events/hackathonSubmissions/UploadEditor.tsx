import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { Pause } from "lucide-react";
import { ActionControl, Field } from "../../../components/ui";
import { uploadProjectFile } from "./upload";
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
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => { onPendingChange?.(pending); return () => onPendingChange?.(false); }, [pending, onPendingChange]);
  async function upload() {
    if (!file || !group) return;
    setError(""); setPending(true); controller.current = new AbortController();
    try {
      const asset = await uploadProjectFile({ file, scope, spec: { group, subtype: "auto" }, allowedOrigins,
        signal: controller.current.signal, progress: setProgress });
      onUploaded(asset); setFile(null); setProgress(0);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t`Upload interrupted. Select the same file to resume.`);
    } finally { setPending(false); }
  }
  return <fieldset disabled={disabled} className="grid gap-4">
    <legend className="text-lg font-semibold text-ink">{t`Upload maker files`}</legend>
    <p className="text-sm text-muted">{t`Upload CAD, PCB, firmware, fabrication files, images, a deck or video. Files are checked before they can be submitted.`}</p>
    <Field label={t`Project file`} error={error || undefined}><input disabled={pending} type="file" className="desk-input min-h-11"
      accept={[...new Set(options.flatMap(format => format.extensions.map(extension => `.${extension}`)))].join(",")}
      onChange={event => {
        const selected = event.target.files?.[0] ?? null;
        setFile(selected);
        const matches = options.filter(format => format.extensions.some(extension => selected?.name.toLowerCase().endsWith(`.${extension}`)));
        setGroup(matches.length === 1 ? matches[0].group : "");
      }} /></Field>
    <Field label={t`File category`}><select disabled={pending} value={group} className="desk-input min-h-11"
      onChange={event => setGroup(event.target.value)}><option value="">{t`Choose a category`}</option>{options.map(format => (
        <option key={format.group} value={format.group}>{format.label}</option>))}</select></Field>
    <div role="status" aria-live="polite" className="text-sm text-muted">{pending ? t`Uploaded ${Math.round(progress / Math.max(file?.size ?? 1, 1) * 100)}%` : t`Interrupted uploads can resume after you select the original file.`}</div>
    <ActionControl primary action={{ label: t`Upload file`, disabled: !file || !group, pending,
      onClick: () => void upload() }} />
    {pending ? <button type="button" className="desk-button min-h-11 gap-2" onClick={() => controller.current?.abort()}>
      <Pause aria-hidden size={20} />{t`Pause upload`}</button> : null}
  </fieldset>;
}
