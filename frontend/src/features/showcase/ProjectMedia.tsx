import { t } from "@lingui/core/macro";
import { useRef, useState } from "react";

import { clearBanner, removeGalleryImage, uploadProjectImage, useProjectMutation } from "./api";
import { errorText } from "./errorText";
import type { ShowcaseProject } from "./types";

/** Banner and gallery of a SAVED project (an image attaches to a row that exists). Uploads use the member presign. */
export function ProjectMedia({ project }: { project: ShowcaseProject & { id: number } }) {
  const bannerInput = useRef<HTMLInputElement>(null);
  const galleryInput = useRef<HTMLInputElement>(null);
  const [caption, setCaption] = useState("");
  const upload = useProjectMutation(uploadProjectImage);
  const clear = useProjectMutation(clearBanner);
  const remove = useProjectMutation(removeGalleryImage);
  const busy = upload.isPending || clear.isPending || remove.isPending;
  const failure = upload.error ?? clear.error ?? remove.error;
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
        <label className="desk-button cursor-pointer">{project.image_url ? t`Replace banner` : t`Upload banner`}
          <input ref={bannerInput} type="file" accept="image/*" className="sr-only" disabled={busy} onChange={() => pick("banner", bannerInput)} /></label>
        {project.image_url ? <button type="button" className="desk-button-ghost" disabled={busy} onClick={() => clear.mutate(project.id)}>{t`Remove banner`}</button> : null}
      </div>
    </div>
    <div className="grid gap-2">
      <span className="text-sm font-semibold text-ink">{t`Gallery`}</span>
      {project.gallery.length ? <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">{project.gallery.map(image => <li key={image.id} className="grid gap-1">
        <img src={image.image_url} alt={image.caption} className="aspect-square w-full rounded-lg bg-hover object-cover" />
        {image.caption ? <span className="break-words text-xs text-muted">{image.caption}</span> : null}
        <button type="button" className="desk-button-ghost" disabled={busy || image.id === undefined}
          onClick={() => image.id !== undefined && remove.mutate({ id: project.id, imageId: image.id })}>{image.caption ? t`Remove image: ${image.caption}` : t`Remove image`}</button>
      </li>)}</ul> : <p className="text-sm text-muted">{t`No gallery images yet.`}</p>}
      {project.gallery.length < 12 ? <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-sm">{t`Caption for the next image`}
          <input className="desk-input" maxLength={200} value={caption} onChange={event => setCaption(event.target.value)} /></label>
        <label className="desk-button cursor-pointer">{t`Add gallery image`}
          <input ref={galleryInput} type="file" accept="image/*" className="sr-only" disabled={busy} onChange={() => pick("gallery", galleryInput)} /></label>
      </div> : <p className="text-sm text-muted">{t`The gallery is full (12 images).`}</p>}
    </div>
    {failure ? <p role="alert" className="text-sm text-danger">{errorText(failure)}</p> : null}
  </div>;
}
