import { ph, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState } from "react";

import { CameraCapture, StatusPill } from "../../../components/ui";
import { GALLERY_ACCEPT, imageUploadMime } from "../../../components/ui/galleryUpload";
import { staffRequest } from "../../../lib/api";
import { uploadToStorage } from "../../../lib/storageUpload";

export type UploadResponse = {
  evidence_id: number;
  upload_url: string;
  fields: Record<string, string>;
  object_key: string;
  method?: string;
  headers?: Record<string, string>;
};

/**
 * Two-step evidence photo upload used by the issue/return flows (hard rule:
 * hardware can't be issued/returned without a photo). Step 1 asks the backend
 * for a presigned POST + an EvidencePhoto row (returns evidence_id). Step 2
 * uploads the file straight to object storage with the presigned fields. The
 * resulting evidence_id is handed back to the parent form via onUploaded.
 */
export function EvidenceUpload({
  makerspaceId,
  evidenceType,
  disabled = false,
  label,
  onUploaded,
  presign,
  initialFile,
}: {
  makerspaceId: number;
  evidenceType: "issue" | "return";
  disabled?: boolean;
  label?: string;
  onUploaded: (evidenceId: number | null) => void;
  /** Override step 1 (the kiosk Station presigns through its own lease-checked route). */
  presign?: (body: { evidence_type: string; content_type: string; size_bytes: number }) => Promise<UploadResponse>;
  /** A photo already in memory (the kiosk's kept offline photo); uploaded once, through the same presign path. */
  initialFile?: File | null;
}) {
  const inputId = useId();
  const photoLabel = label || (evidenceType === "issue" ? t`Issue photo` : t`Return photo`);
  const [status, setStatus] = useState<"idle" | "uploading" | "done" | "error">("idle");
  const [error, setError] = useState("");
  const [fileName, setFileName] = useState("");
  // screens-02a F8: a failed photo is kept, so it can be sent again without choosing or taking it a second time.
  const [failedFile, setFailedFile] = useState<File | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraSupported] = useState(
    () => typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia,
  );

  const sentInitial = useRef<File | null>(null);
  useEffect(() => {
    if (!initialFile || sentInitial.current === initialFile) return;
    sentInitial.current = initialFile;
    void handleFile(initialFile);
    // handleFile is recreated each render; the ref keeps this to one upload per handed-over file.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialFile]);

  async function handleFile(file: File) {
    setStatus("uploading");
    setError("");
    setFileName(file.name);
    setFailedFile(null);
    onUploaded(null); // invalidate any prior upload until this one completes
    try {
      const body = { evidence_type: evidenceType, content_type: imageUploadMime(file), size: file.size, size_bytes: file.size };
      const presigned = presign
        ? await presign(body)
        : await staffRequest<UploadResponse>(
          `/admin/makerspaces/${makerspaceId}/uploads/evidence-url`,
          { method: "POST", body: JSON.stringify(body) },
        );
      if (presigned.method === "PUT") {
        const upload = await uploadToStorage(presigned.upload_url, {
          method: "PUT",
          body: file,
          headers: presigned.headers,
        });
        if (!upload.ok) throw new Error(t`Storage upload failed (${ph({ uploadStatus: upload.status })})`);
      } else {
        const formData = new FormData();
        Object.entries(presigned.fields).forEach(([key, value]) => formData.append(key, value));
        formData.append("file", file);
        // Direct presigned POST to object storage - no auth header, and we must NOT
        // set Content-Type so the browser adds the multipart boundary itself.
        const upload = await uploadToStorage(presigned.upload_url, { method: "POST", body: formData });
        if (!upload.ok) throw new Error(t`Storage upload failed (${ph({ uploadStatus: upload.status })})`);
      }
      setStatus("done");
      onUploaded(presigned.evidence_id);
    } catch (err) {
      setStatus("error");
      setError(err instanceof Error ? err.message : t`Upload failed.`);
      onUploaded(null);
      setFailedFile(file);
      // Without this, picking the same file again fires no change event.
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  return (
    <div className="@container grid gap-3 rounded-xl border border-dashed border-line bg-surface p-4">
      {label ? (
        <label className="block font-medium text-ink" htmlFor={inputId}>
          {label}
        </label>
      ) : null}
      {/* When a visible <label> names the control, aria-label must go: it would override the
          visible text, leaving the accessible name saying something the sighted user never reads. */}
      {/* In a narrow column the camera button takes the full row, so the photo is a thumb tap away. */}
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        <input
          ref={inputRef}
          id={inputId}
          aria-label={label ? undefined : photoLabel}
          type="file"
          accept={GALLERY_ACCEPT}
          disabled={disabled || status === "uploading"}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) handleFile(file);
          }}
          className="desk-input min-h-11 min-w-0 flex-1 basis-full @sm:basis-0 file:mr-3 file:min-h-11 file:rounded-control file:border-0 file:bg-accent file:px-3 file:text-sm file:font-semibold file:text-on-accent"
        />
        {cameraSupported ? (
          <button className="desk-button min-h-11 w-full @sm:w-auto" type="button" aria-label={t`Camera for ${photoLabel}`} disabled={disabled || status === "uploading"} onClick={() => setCameraOpen(true)}>
            {t`Camera`}</button>
        ) : null}
      </div>
      <CameraCapture open={cameraOpen} onClose={() => setCameraOpen(false)} onCapture={(file) => { void handleFile(file); }} label={photoLabel} />
      {/* ONE persistent live region, not three conditional ones: a role="status" element that is
          inserted at the same moment its text appears is frequently not announced, because the
          region was not in the DOM for the screen reader to observe changing. */}
      <p
        role="status"
        aria-live="polite"
        className={`text-xs ${status === "error" ? "text-danger" : status === "done" ? "text-success-ink" : "text-muted"}`}
      >
        {status === "uploading"
          ? t`Uploading ${fileName}…`
          : status === "done"
            ? <StatusPill tone="success" label={t`Photo uploaded`} />
            : status === "error"
              ? error
              : ""}
      </p>
      {failedFile ? <button className="desk-button min-h-11 w-fit" type="button" disabled={disabled} onClick={() => { void handleFile(failedFile); }}>{t`Try again`}</button> : null}
    </div>
  );
}
