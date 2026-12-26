import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { Camera, CircleCheck, ImageUp } from "lucide-react";

import { CameraCapture } from "../../components/ui";
import { StructuredApiError } from "../../lib/api/errors";
import { GALLERY_ACCEPT, imageUploadMime } from "../../components/ui/galleryUpload";
import {
  requestPublicEvidenceUpload,
  uploadPublicEvidenceFile,
} from "./selfCheckoutApi";

export function PublicEvidenceUpload({
  slug,
  evidenceType,
  disabled = false,
  onUploaded,
  contactEmail,
  contactCode = "",
}: {
  slug: string;
  evidenceType: "issue" | "return";
  disabled?: boolean;
  onUploaded: (evidenceId: number | null, evidenceGrant?: string) => void;
  // Account-less upload (#91): the borrower's email, which the returned grant is bound to.
  contactEmail?: string;
  // The code sent to that email: the server checks it before it opens an upload, and the handover spends it.
  contactCode?: string;
}) {
  const [status, setStatus] = useState<"idle" | "uploading" | "done" | "error">("idle");
  const [error, setError] = useState("");
  const [fileName, setFileName] = useState("");
  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraSupported] = useState(
    () => typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia,
  );
  const label = evidenceType === "issue" ? t`Issue photo` : t`Return photo`;
  const needsEmail = contactEmail !== undefined && !contactEmail.includes("@");
  const needsCode = contactEmail !== undefined && !needsEmail && !/^\d{6}$/.test(contactCode);
  const busy = disabled || status === "uploading" || needsEmail || needsCode;

  // Callers pass an inline callback, so its identity changes every render; reset only when the
  // evidence type or contact email changes, through the latest callback, or a finished upload would be discarded.
  const uploadGeneration = useRef(0);
  const onUploadedRef = useRef(onUploaded);
  onUploadedRef.current = onUploaded;
  // On mount there is nothing to reset, and this runs a moment after the field appears: a photo chosen in
  // that moment is already uploading, and a reset would hide it.
  const resetFor = useRef(`${evidenceType}:${contactEmail}`);
  useEffect(() => {
    const owner = `${evidenceType}:${contactEmail}`;
    if (resetFor.current !== owner) {
      resetFor.current = owner;
      setStatus("idle");
      setError("");
      setFileName("");
      setCameraOpen(false);
      onUploadedRef.current(null);
    }
    return () => { uploadGeneration.current += 1; };
  }, [evidenceType, contactEmail]);

  async function handleFile(file: File) {
    const generation = ++uploadGeneration.current;
    setStatus("uploading");
    setError("");
    setFileName(file.name);
    onUploaded(null);
    try {
      const presigned = await requestPublicEvidenceUpload(slug, {
        evidence_type: evidenceType,
        content_type: imageUploadMime(file),
        size: file.size, size_bytes: file.size,
        ...(contactEmail !== undefined ? { contact_email: contactEmail, email_code: contactCode } : {}),
      });
      await uploadPublicEvidenceFile(presigned, file);
      if (generation !== uploadGeneration.current) return;
      setStatus("done");
      onUploaded(presigned.evidence_id, presigned.evidence_grant);
    } catch (err) {
      if (generation !== uploadGeneration.current) return;
      setStatus("error");
      // A server refusal says what is wrong; a dropped or stalled connection gets a way forward (F13).
      setError(err instanceof StructuredApiError ? err.message
        : t`The photo did not upload. Check the connection, then take or choose the photo again.`);
      onUploaded(null);
    }
  }

  // Two full-width rows, never side by side: a native file input squeezed beside a button collapses
  // into a sliver of its "Choose file" swatch in a narrow panel. The input itself stays the labelled,
  // focusable control; the visible button is its <label>, so a tap anywhere on it opens the picker.
  return (
    <div className="grid min-w-0 gap-2">
      <p className="text-sm font-semibold text-ink">{label}</p>
      {needsEmail ? <p className="text-sm text-muted">{t`Enter your email above before adding the photo.`}</p> : null}
      {needsCode ? <p className="text-sm text-muted">{t`Enter the code we emailed you before adding the photo.`}</p> : null}
      {cameraSupported ? (
        <button className="desk-button w-full" type="button" aria-label={status === "done" ? t`Retake with camera for ${label}` : t`Take photo with camera for ${label}`} disabled={busy} onClick={() => setCameraOpen(true)}>
          <Camera aria-hidden="true" size={18} />
          {status === "done" ? t`Retake with camera` : t`Take photo with camera`}
        </button>
      ) : null}
      <label className={`desk-button w-full cursor-pointer has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-focus ${busy ? "pointer-events-none border-line bg-surface text-muted" : ""}`}>
        <ImageUp aria-hidden="true" size={18} />
        <span className="min-w-0 truncate">{status === "done" ? t`Choose another file` : cameraSupported ? t`Choose a file instead` : t`Choose file`}</span>
        <input
          aria-label={label}
          type="file"
          accept={GALLERY_ACCEPT}
          disabled={busy}
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) handleFile(file);
          }}
          className="sr-only"
        />
      </label>
      <CameraCapture open={cameraOpen} onClose={() => setCameraOpen(false)} onCapture={(file) => { void handleFile(file); }} label={label} />
      {/* ONE persistent live region, not three conditional ones: a role="status" element that is
          inserted at the same moment its text appears is frequently not announced, because the
          region was not in the DOM for the screen reader to observe changing. */}
      <p
        role="status"
        aria-live="polite"
        className={`flex min-w-0 items-center gap-2 text-sm [overflow-wrap:anywhere] ${status === "error" ? "text-danger" : status === "done" ? "font-semibold text-success-ink" : "text-muted"}`}
      >
        {status === "uploading"
          ? t`Uploading ${fileName}...`
          : status === "done"
            ? <><CircleCheck aria-hidden="true" size={16} className="shrink-0" />{t`Photo uploaded`}</>
            : status === "error"
              ? error
              : ""}
      </p>
    </div>
  );
}
