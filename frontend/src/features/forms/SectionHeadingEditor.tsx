import { ph, t } from "@lingui/core/macro";
import { Heading, Image as ImageIcon, Text, Trash2 } from "lucide-react";

import { ownImage } from "./FormSectionHeading";
import type { FormSection, Question } from "./types";

/**
 * One block in the v2 form builder (parity O-B2, JOIN-B): a heading, a description text or an image. A block has no
 * answer: it only sits above a question, so its one structural choice is which question that is. Members see it only
 * while at least one question beneath it (up to the next block) is visible. Images must be public https links.
 */
export function SectionHeadingEditor({ section, questions, onChange, onRemove }: {
  section: FormSection; questions: Question[]; onChange: (section: FormSection) => void; onRemove: () => void;
}) {
  const kind = section.kind ?? "heading";
  const update = (patch: Partial<FormSection>) => onChange({ ...section, ...patch });
  const name = section.heading.trim() || t`Untitled heading`;
  const Icon = kind === "image" ? ImageIcon : kind === "description" ? Text : Heading;
  const title = kind === "image" ? t`Image` : kind === "description" ? t`Description` : t`Section heading`;
  return <div role="group" aria-label={t`${title}: ${name}`}
    className="grid gap-3 rounded-xl border border-dashed border-outline bg-surface p-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <p className="flex items-center gap-2 text-sm font-semibold text-ink"><Icon size={18} aria-hidden="true" />{title}</p>
      <button className="desk-button-danger-outline" type="button" aria-label={kind === "heading" ? t`Remove heading ${name}` : t`Remove ${title} ${name}`} onClick={onRemove}>
        <Trash2 size={20} aria-hidden="true" /></button>
    </div>
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="grid gap-1 text-sm">{kind === "heading" ? t`Heading` : t`Title (optional)`}
        <input className="desk-input" required={kind === "heading"} maxLength={120} value={section.heading} onChange={event => update({ heading: event.target.value })} />
      </label>
      <label className="grid gap-1 text-sm">{t`Shown above`}
        <select className="desk-input max-w-full" value={section.before} onChange={event => update({ before: event.target.value })}>
          {questions.map((question, index) => <option key={question.id} value={question.id}>{t`Question ${ph({ number: index + 1 })}: ${ph({ questionLabel: question.label })}`}</option>)}
        </select>
      </label>
    </div>
    {kind === "description" ? <label className="grid gap-1 text-sm">{t`Description text`}
      <textarea className="desk-input min-h-24" required maxLength={5000} value={section.body ?? ""} onChange={event => update({ body: event.target.value })} /></label> : null}
    {kind === "image" ? <div className="grid gap-3 sm:grid-cols-2">
      <label className="grid gap-1 text-sm">{t`Image link (https)`}
        <input className="desk-input" type="url" required pattern="https://.*" maxLength={2048} value={section.image_url ?? ""} onChange={event => update({ image_url: event.target.value })} /></label>
      <label className="grid gap-1 text-sm">{t`Describe the image for screen readers`}
        <input className="desk-input" required maxLength={200} value={section.alt ?? ""} onChange={event => update({ alt: event.target.value })} /></label>
      {section.image_url && !ownImage(section.image_url) ? <p className="text-sm text-muted sm:col-span-2">{t`This image is on another site, so people see a link to it instead of the picture.`}</p> : null}
    </div> : null}
    <label className="grid gap-1 text-sm">{kind === "image" ? t`Caption (optional)` : t`Help text (optional)`}
      <textarea className="desk-input min-h-16" maxLength={1000} value={section.help ?? ""}
        onChange={event => update({ help: event.target.value || undefined })} />
    </label>
    {/* `page_break` is stored but no form screen splits into pages yet, so there is no control for it (screens-07 F12). */}
  </div>;
}
