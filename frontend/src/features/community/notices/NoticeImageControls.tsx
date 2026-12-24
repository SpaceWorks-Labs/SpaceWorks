import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { ConfirmDialog, ErrorText, Field } from "../../../components/ui";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { guestErrorText } from "../../guestPasses/api";
import { noticeStaffApi, type StaffNotice } from "./api";
import { NoticeImage } from "./NoticeImage";
import { useUnsavedWork } from "../../../lib/unsavedWork";

/** Add, replace or remove one notice's picture. Needs page-editing authority on the server; a refusal is shown as is. */
export function NoticeImageControls({ makerspaceId, notice, onChanged }: { makerspaceId: number; notice: StaffNotice; onChanged: () => void }) {
  const [confirming, setConfirming] = useState<"replace" | "remove" | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [alt, setAlt] = useState("");
  useUnsavedWork(alt !== "");
  const upload = useMutation({
    mutationFn: () => noticeStaffApi.uploadImage(makerspaceId, notice.id, file!, alt.trim()),
    onSuccess: () => { setConfirming(null); setFile(null); setAlt(""); onChanged(); },
  });
  const remove = useMutation({ mutationFn: () => noticeStaffApi.removeImage(makerspaceId, notice.id), onSuccess: () => { setConfirming(null); onChanged(); } });
  const replacing = confirming === "replace";
  const error = upload.error;
  const errors = placeFieldErrors(error, ["file", "alt_text"], error ? guestErrorText(error) : "");
  const pending = upload.isPending || remove.isPending;
  const ready = Boolean(file && alt.trim() && !pending);
  const send = () => { if (ready) { remove.reset(); upload.mutate(); } };
  const removePicture = () => { upload.reset(); remove.mutate(); };
  return <div className="grid gap-2 basis-full">
    {notice.has_image ? <NoticeImage queryKey={["notice-image", "staff", makerspaceId, notice.id, notice.updated_at]} alt={notice.image_alt}
      load={() => noticeStaffApi.image(makerspaceId, notice.id)} /> : null}
    <form className="flex flex-wrap items-end gap-2" aria-label={t`Picture for ${ph({ title: notice.title })}`}
      onSubmit={(event) => { event.preventDefault(); if (ready) { if (notice.has_image) { upload.reset(); setConfirming("replace"); } else send(); } }}>
      <Field label={notice.has_image ? t`Replace picture` : t`Add a picture`} error={errors.on("file")} optional className="min-w-48 flex-1">
        <input className="desk-input" type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
      </Field>
      <Field label={t`Picture description`} error={errors.on("alt_text")} className="min-w-48 flex-1"><input className="desk-input" maxLength={200} value={alt} onChange={(event) => setAlt(event.target.value)} /></Field>
      <button type="submit" className="desk-button min-h-11" disabled={!ready}>{upload.isPending ? t`Uploading…` : t`Upload picture`}</button>
      {notice.has_image ? <button type="button" className="desk-button-ghost min-h-11" disabled={pending} onClick={() => { remove.reset(); setConfirming("remove"); }}>{t`Remove picture`}</button> : null}
    </form>
    <ConfirmDialog open={confirming === "remove"} tone="danger" title={t`Remove picture`} confirmLabel={remove.error && isRetryable(remove.error) ? t`Retry` : t`Remove picture`}
      message={t`The notice will stay visible without its picture. You can upload another picture later.`}
      pending={remove.isPending} error={remove.error} onCancel={() => setConfirming(null)} onConfirm={removePicture} />
    <ConfirmDialog open={replacing} tone="danger" title={t`Replace picture`} confirmLabel={upload.error && isRetryable(upload.error) ? t`Retry` : t`Replace picture`}
      message={t`The new picture replaces the one displayed on this notice.`} pending={upload.isPending}
      error={upload.error} onCancel={() => setConfirming(null)} onConfirm={send} />
    {!replacing && errors.general ? <ErrorText message={errors.general}
      onRetry={error && isRetryable(error) && ready ? send : undefined} /> : null}
  </div>;
}
