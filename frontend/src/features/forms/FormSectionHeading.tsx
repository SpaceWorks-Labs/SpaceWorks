import { t } from "@lingui/core/macro";
import { useState } from "react";
import { API_V1_URL } from "../../lib/api";
import { deploymentStorageOrigins } from "../../lib/storageOrigins";
import { safeExternalUrl } from "../../lib/urlSafety";
import type { FormSection } from "./types";

/** Decision 2206: a picture loads only from this site or its own storage, in every kind of installation. */
export function ownImage(value: string | undefined): boolean {
  try { return [...deploymentStorageOrigins(), new URL(API_V1_URL, window.location.origin).origin].includes(new URL(value ?? "", window.location.origin).origin); } catch { return false; }
}

/** A picture on another site, or one that will not load, is offered as a link instead of a broken image. */
function FormImage({ url, alt }: { url?: string; alt: string }) {
  const [failed, setFailed] = useState(false);
  if (ownImage(url) && !failed) return <img src={url} alt={alt} loading="lazy" onError={() => setFailed(true)} className="max-h-96 max-w-full rounded-xl border border-line object-contain" />;
  const href = safeExternalUrl(url);
  return <p className="text-sm text-ink">{href ? <a href={href} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 items-center font-semibold text-accent-ink underline underline-offset-2">{t`Open the image: ${alt}`}</a> : alt}</p>;
}

/** A form block (parity O-B2, JOIN-B): a heading, a description or an image the author wrote; never an answer. */
export function FormSectionHeading({ section }: { section: FormSection }) {
  if (section.kind === "description") return <div className="grid gap-1 pt-2 first:pt-0">
    {section.heading ? <h3 className="title-section text-ink">{section.heading}</h3> : null}
    <p className="max-w-prose whitespace-pre-line text-sm text-ink">{section.body}</p>
  </div>;
  if (section.kind === "image") return <figure className="grid gap-1 pt-2 first:pt-0">
    <FormImage key={section.image_url} url={section.image_url} alt={section.alt ?? ""} />
    {section.help ? <figcaption className="max-w-prose text-sm text-muted">{section.help}</figcaption> : null}
  </figure>;
  return <div className="grid gap-1 border-b border-line pb-2 pt-2 first:pt-0">
    <h3 className="title-section text-ink">{section.heading}</h3>
    {section.help ? <p className="max-w-prose text-sm text-muted">{section.help}</p> : null}
  </div>;
}
