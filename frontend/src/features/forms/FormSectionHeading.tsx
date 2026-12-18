import type { FormSection } from "./types";

/** A form block (parity O-B2, JOIN-B): a heading, a description or an image the author wrote; never an answer. */
export function FormSectionHeading({ section }: { section: FormSection }) {
  if (section.kind === "description") return <div className="grid gap-1 pt-2 first:pt-0">
    {section.heading ? <h3 className="title-section text-ink">{section.heading}</h3> : null}
    <p className="max-w-prose whitespace-pre-line text-sm text-ink">{section.body}</p>
  </div>;
  if (section.kind === "image") return <figure className="grid gap-1 pt-2 first:pt-0">
    <img src={section.image_url} alt={section.alt ?? ""} loading="lazy" className="max-h-96 max-w-full rounded-xl border border-line object-contain" />
    {section.help ? <figcaption className="max-w-prose text-sm text-muted">{section.help}</figcaption> : null}
  </figure>;
  return <div className="grid gap-1 border-b border-line pb-2 pt-2 first:pt-0">
    <h3 className="title-section text-ink">{section.heading}</h3>
    {section.help ? <p className="max-w-prose text-sm text-muted">{section.help}</p> : null}
  </div>;
}
