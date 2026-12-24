import { ph, t } from "@lingui/core/macro";
import { X } from "lucide-react";
import { IconButton } from "../../../components/ui";
import type { ProfileLink, ProfileSkill } from "../../profile/publicProfileApi";
import { SKILL_LEVELS } from "../../profile/profileFormat";
import { Field } from "./Field";

export const MAX_DOMAINS = 20;
export const MAX_SKILLS = 30;
export const MAX_LINKS = 10;

/** True for what the server accepts: https and no credentials in the URL. */
export function isPublicLink(url: string) {
  try { const parsed = new URL(url); return parsed.protocol === "https:" && !parsed.username && !parsed.password; } catch { return false; }
}

export function SkillsField({ skills, onChange }: { skills: ProfileSkill[]; onChange: (next: ProfileSkill[]) => void }) {
  const update = (index: number, changes: Partial<ProfileSkill>) => onChange(skills.map((row, position) => position === index ? { ...row, ...changes } : row));
  return <Field id={skills.length ? "profile-skill-0" : undefined} label={t`Skills and languages`} hint={t`Rate yourself: familiar, comfortable or fluent.`}>
    <div className="grid gap-2">
      {skills.map((skill, index) => <div key={index} className="flex flex-wrap gap-2">
        <input id={`profile-skill-${index}`} aria-label={t`Skill ${ph({ number: index + 1 })}`} className="desk-input min-w-0 grow basis-40" maxLength={60}
          placeholder={t`e.g. Python`} value={skill.name} onChange={event => update(index, { name: event.target.value })} />
        <select aria-label={t`Level for skill ${ph({ number: index + 1 })}`} className="desk-input w-auto" value={skill.level}
          onChange={event => update(index, { level: Number(event.target.value) })}>
          {SKILL_LEVELS().map((label, level) => <option key={label} value={level + 1}>{label}</option>)}
        </select>
        <IconButton label={t`Remove skill ${ph({ number: index + 1 })}`} onClick={() => onChange(skills.filter((_, position) => position !== index))}><X aria-hidden="true" className="h-4 w-4" /></IconButton>
      </div>)}
      <button type="button" className="desk-button-ghost w-fit" disabled={skills.length >= MAX_SKILLS}
        onClick={() => onChange([...skills, { name: "", level: 1 }])}>{t`Add a skill`}</button>
    </div>
  </Field>;
}

const linkKinds = () => ({ Website: t`Website`, GitHub: t`GitHub`, X: t`X`, LinkedIn: t`LinkedIn`, Instagram: t`Instagram`, Other: t`Other` });

export function LinksField({ links, onChange }: { links: ProfileLink[]; onChange: (next: ProfileLink[]) => void }) {
  const labels = linkKinds();
  const update = (index: number, changes: Partial<ProfileLink>) => onChange(links.map((row, position) => position === index ? { ...row, ...changes } : row));
  return <Field id={links.length ? "profile-link-0" : undefined} label={t`Links`} hint={t`Shown as buttons on your public page. HTTPS links only.`}>
    <div className="grid gap-2">
      {links.map((link, index) => {
        const bad = link.url.trim() !== "" && !isPublicLink(link.url.trim());
        return <div key={index} className="grid gap-1">
          <div className="flex flex-wrap gap-2">
            <select aria-label={t`Link ${ph({ number: index + 1 })} type`} className="desk-input w-auto" value={Object.prototype.hasOwnProperty.call(labels, link.kind) ? link.kind : "Other"}
              onChange={event => update(index, { kind: event.target.value })}>
              {Object.entries(labels).map(([kind, label]) => <option key={kind} value={kind}>{label}</option>)}
            </select>
            <input id={`profile-link-${index}`} aria-label={t`Link ${ph({ number: index + 1 })} URL`} type="url" inputMode="url" className="desk-input min-w-0 grow basis-48"
              placeholder="https://…" maxLength={500} value={link.url} aria-invalid={bad || undefined}
              aria-describedby={bad ? `profile-link-${index}-error` : undefined} onChange={event => update(index, { url: event.target.value })} />
            <IconButton label={t`Remove link ${ph({ number: index + 1 })}`} onClick={() => onChange(links.filter((_, position) => position !== index))}><X aria-hidden="true" className="h-4 w-4" /></IconButton>
          </div>
          {bad ? <p id={`profile-link-${index}-error`} className="text-sm text-danger">{t`Use a link that starts with https://.`}</p> : null}
        </div>;
      })}
      <button type="button" className="desk-button-ghost w-fit" disabled={links.length >= MAX_LINKS}
        onClick={() => onChange([...links, { kind: "Website", url: "" }])}>{t`Add a link`}</button>
    </div>
  </Field>;
}
