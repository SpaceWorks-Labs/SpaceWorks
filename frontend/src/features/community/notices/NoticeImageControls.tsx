import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { Field } from "../../../components/ui";
import { guestErrorText } from "../../guestPasses/api";
import { noticeStaffApi, type StaffNotice } from "./api";
import { NoticeImage } from "./NoticeImage";

/** Add, replace or remove one notice's picture. Needs page-editing authority on the server; a refusal is shown as is. */
export function NoticeImageControls({ makerspaceId, notice, onChanged }: { makerspaceId: number; notice: StaffNotice; onChanged: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [alt, setAlt] = useState("");
  const upload = useMutation({
    mutationFn: () => noticeStaffApi.uploadImage(makerspaceId, notice.id, file!, alt.trim()),
    onSuccess: () => { setFile(null); setAlt(""); onChanged(); },
  });
  const remove = useMutation({ mutationFn: () => noticeStaffApi.removeImage(makerspaceId, notice.id), onSuccess: onChanged });
  const error = upload.error ?? remove.error;
  return <div className="grid gap-2 basis-full">
    {notice.has_image ? <NoticeImage queryKey={["notice-image", "staff", makerspaceId, notice.id, notice.updated_at]} alt={notice.image_alt}
      load={() => noticeStaffApi.image(makerspaceId, notice.id)} /> : null}
    <form className="flex flex-wrap items-end gap-2" aria-label={t`Picture for ${notice.title}`}
      onSubmit={(event) => { event.preventDefault(); if (file) upload.mutate(); }}>
      <Field label={notice.has_image ? t`Replace picture` : t`Add a picture`} optional className="min-w-48 flex-1">
        <input className="desk-input" type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
      </Field>
      <Field label={t`Picture description`} className="min-w-48 flex-1"><input className="desk-input" maxLength={200} value={alt} onChange={(event) => setAlt(event.target.value)} /></Field>
      <button type="submit" className="desk-button min-h-11" disabled={upload.isPending || !file || !alt.trim()}>{upload.isPending ? t`Uploading…` : t`Upload picture`}</button>
      {notice.has_image ? <button type="button" className="desk-button-ghost min-h-11" disabled={remove.isPending} onClick={() => remove.mutate()}>{t`Remove picture`}</button> : null}
    </form>
    {error ? <p role="alert" className="text-sm text-danger">{guestErrorText(error)}</p> : null}
  </div>;
}
