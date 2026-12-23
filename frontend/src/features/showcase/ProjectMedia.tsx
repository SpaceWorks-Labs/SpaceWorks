import { ph, t } from "@lingui/core/macro";
import { useRef, useState } from "react";

import { ConfirmDialog } from "../../components/ui";
import { clearBanner, removeGalleryImage, uploadProjectImage, useProjectMutation } from "./api";
import { errorText } from "./errorText";
import type { ShowcaseProject } from "./types";

/** Banner and gallery of a SAVED project (an image attaches to a row that exists). Uploads use the member presign. */
export function ProjectMedia({ project }: { project: ShowcaseProject & { id: number } }) {
  const bannerInput = useRef<HTMLInputElement>(null);
  const galleryInput = useRef<HTMLInputElement>(null);
  const [caption, setCaption] = useState("");
  const [removing, setRemoving] = useState<"banner" | { id: number; label: string } | null>(null);
  const upload = useProjectMutation(uploadProjectImage);
  const clear = useProjectMutation(clearBanner);
  const remove = useProjectMutation(removeGalleryImage);
  const busy = upload.isPending || clear.isPending || remove.isPending;
  const removalError = removing === "banner" ? clear.error : remove.error;
  const confirmRemoval = () => {
    const onSuccess = () => setRemoving(null);
    if (removing === "banner") clear.mutate(project.id, { onSuccess });
    else if (removing) remove.mutate({ id: project.id, imageId: removing.id }, { onSuccess });
  };
  const pick = (as: "banner" | "gallery", input: React.RefObject<HTMLInputElement | null>) => {
    const file = input.current?.files?.[0];
    if (!file) return;
    upload.mutate({ id: project.id, file, as, caption: as === "gallery" ? caption.trim() : undefined }, {
      onSuccess: () => { if (as === "gallery") setCaption(""); },
      onSettled: () => { if (input.current) input.current.value = ""; },
    });
  };
  return <div className="grid gap-4">
    <div className="grid gap-2">
      <span className="text-sm font-semibold text-ink">{t`Banner image`}</span>
      {project.image_url ? <img src={project.image_url} alt={t`Current banner`} className="aspect-video w-full max-w-md rounded-lg bg-hover object-cover" /> : null}
      <div className="flex flex-wrap gap-2">
        <label className="desk-button cursor-pointer has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-focus">{project.image_url ? t`Replace banner` : t`Upload banner`}
          <input ref={bannerInput} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" disabled={busy} onChange={() => pick("banner", bannerInput)} /></label>
        {project.image_url ? <button type="button" className="desk-button-ghost" disabled={busy} onClick={() => { clear.reset(); setRemoving("banner"); }}>{t`Remove banner`}</button> : null}
      </div>
    </div>
    <div className="grid gap-2">
      <span className="text-sm font-semibold text-ink">{t`Gallery`}</span>
      {project.gallery.length ? <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">{project.gallery.map((image, index) => <li key={image.id} className="grid gap-1">
        <img src={image.image_url} alt={image.caption} className="aspect-square w-full rounded-lg bg-hover object-cover" />
        {image.caption ? <span className="break-words text-xs text-muted">{image.caption}</span> : null}
        <button type="button" className="desk-button-ghost" disabled={busy || image.id === undefined}
          onClick={() => {
            if (image.id === undefined) return;
            remove.reset();
            setRemoving({ id: image.id, label: image.caption || t`Gallery image ${ph({ number: index + 1 })}` });
          }}>{image.caption ? t`Remove image: ${ph({ caption: image.caption })}` : t`Remove image`}</button>
      </li>)}</ul> : <p className="text-sm text-muted">{t`No gallery images yet.`}</p>}
      {project.gallery.length < 12 ? <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-sm">{t`Caption for the next image`}
          <input className="desk-input" maxLength={200} value={caption} onChange={event => setCaption(event.target.value)} /></label>
        <label className="desk-button cursor-pointer has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-focus">{t`Add gallery image`}
          <input ref={galleryInput} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" disabled={busy} onChange={() => pick("gallery", galleryInput)} /></label>
      </div> : <p className="text-sm text-muted">{t`The gallery is full (12 images).`}</p>}
    </div>
    {upload.error ? <p role="alert" className="text-sm text-danger">{errorText(upload.error)}</p> : null}
    <ConfirmDialog open={removing !== null} tone="danger" title={t`Remove project image?`} confirmLabel={t`Remove`}
      message={removing === "banner" ? t`Remove the banner image from ${ph({ projectTitle: project.title })}?` : removing ? t`Remove ${ph({ removingLabel: removing.label })} from the gallery?` : ""}
      pending={clear.isPending || remove.isPending} error={removalError ? new Error(errorText(removalError)) : undefined}
      onCancel={() => setRemoving(null)} onConfirm={confirmRemoval} />
  </div>;
}
