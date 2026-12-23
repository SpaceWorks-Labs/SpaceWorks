import { t } from "@lingui/core/macro";
import { useId } from "react";
import { ErrorText, Field, SettingsSection } from "../../../components/ui";
import { LinksField, SkillsField } from "../../members/memberProfile/PublicContentFields";
import type { ProfileDraft } from "./profileDraft";
import { SectionToggle } from "./SectionToggle";

/** Skills (with their domains), links, interests and languages: each has its own show switch. */
export function SkillsLinksFields({ draft, onChange, errorFor }: {
  draft: ProfileDraft; onChange: (changes: Partial<ProfileDraft>) => void; errorFor?: (field: string) => string | undefined;
}) {
  const id = useId();
  const skillsError = errorFor?.("skills");
  const linksError = errorFor?.("links");
  return <>
    <SettingsSection title={t`Skills`}>
      <Field error={errorFor?.("domains")} label={t`Domains`} hint={t`What you work in, comma separated. Shown as chips.`}>
        <input id="profile-domains" className="desk-input w-full" value={draft.domains} onChange={event => onChange({ domains: event.target.value })} />
      </Field>
      <div role="group" aria-label={t`Skills`} aria-describedby={skillsError ? id + "-skills-error" : undefined}>
        <SkillsField skills={draft.skills} onChange={skills => onChange({ skills })} />
        {skillsError ? <div id={id + "-skills-error"}><ErrorText message={skillsError} /></div> : null}
      </div>
      <div className="py-3"><SectionToggle section="skills" label={t`Show my skills`} /></div>
    </SettingsSection>
    <SettingsSection title={t`Links`}>
      <div role="group" aria-label={t`Profile links`} aria-describedby={linksError ? id + "-links-error" : undefined}>
        <LinksField links={draft.links} onChange={links => onChange({ links })} />
        {linksError ? <div id={id + "-links-error"}><ErrorText message={linksError} /></div> : null}
      </div>
      <div className="py-3"><SectionToggle section="links" label={t`Show my links`} /></div>
    </SettingsSection>
    <SettingsSection title={t`Interests and languages`}>
      <Field error={errorFor?.("interests")} label={t`Interests`} hint={t`Comma separated`}>
        <input id="profile-interests" className="desk-input w-full" value={draft.interests} onChange={event => onChange({ interests: event.target.value })} />
      </Field>
      <Field error={errorFor?.("languages")} label={t`Languages`} hint={t`Comma separated`}>
        <input id="profile-languages" className="desk-input w-full" value={draft.languages} onChange={event => onChange({ languages: event.target.value })} />
      </Field>
      <div className="py-3"><SectionToggle section="interests" label={t`Show my interests and languages`} /></div>
    </SettingsSection>
  </>;
}
