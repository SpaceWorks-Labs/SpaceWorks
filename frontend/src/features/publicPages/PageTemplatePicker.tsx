import { t } from "@lingui/core/macro";
import { useState } from "react";
import { pageInput, pageLabel } from "./documentDefaults";
import { applyTemplate, pageTemplates } from "./pageTemplates";
import type { PageDocument, SectionType } from "./pageTypes";

export function PageTemplatePicker({ document, allowed, maxSections, disabled, onChange }: {
  document: PageDocument; allowed: SectionType[]; maxSections?: number; disabled: boolean; onChange: (document: PageDocument) => void;
}) {
  const templates = pageTemplates();
  const [key, setKey] = useState("");
  const chosen = templates.find(template => template.key === key);
  return <section aria-label={t`Page templates`} className="grid min-w-0 gap-2">
    <div className="flex flex-wrap items-end gap-3">
      <label className={`${pageLabel} flex-1`}>{t`Start from a template`}<select className={pageInput} value={key} disabled={disabled} onChange={e => setKey(e.target.value)}>
        <option value="">{t`Choose a template`}</option>{templates.map(template => <option key={template.key} value={template.key}>{template.label}</option>)}</select></label>
      <button type="button" className="desk-button" disabled={disabled || !chosen} onClick={() => { if (chosen) { onChange(applyTemplate(document, chosen, allowed, maxSections)); setKey(""); } }}>{t`Add template sections`}</button>
    </div>
    <p className="text-sm text-muted">{chosen ? chosen.description : t`Adds a set of sections you can then edit. Your existing sections are kept.`}</p>
  </section>;
}
