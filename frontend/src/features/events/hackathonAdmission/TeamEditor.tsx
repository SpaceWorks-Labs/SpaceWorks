import { t } from "@lingui/core/macro";
import { Card } from '../../../components/ui'
import type { Team } from './types'
import { ChangedElsewhereNote } from '../../../components/ui/ChangedElsewhereNote'
import { useServerDraft } from '../../../lib/useServerDraft'

type Draft = { name: string; intro: string; skills: string; seeking: boolean }

export function TeamEditor({ team, pending, onSave }: { team?: Team; pending: boolean
  onSave: (body: Record<string, unknown>, onDone: () => void) => void }) {
  // screens-05 F7, r2 F5: a newer team never replaces what was typed here, and text typed while a save runs stays.
  const { value: draft, set, saved, edited, changedElsewhere } = useServerDraft<Draft>({ name: team?.name ?? '', intro: team?.finder_intro ?? '',
    skills: team?.skills.join(', ') ?? '', seeking: team?.seeking_members ?? false })
  const { name, intro, skills, seeking } = draft
  const change = (patch: Partial<Draft>) => set(current => ({ ...current, ...patch }))
  return <Card><form className="grid gap-4" onSubmit={event => { event.preventDefault(); onSave({
    expected_version: team?.version ?? 0, name, finder_intro: intro,
    skills: skills.split(',').map(s => s.trim()).filter(Boolean), seeking_members: seeking }, () => saved(draft)) }}>
    <label className="grid gap-1 text-sm text-ink">{t`Team name`}<input required maxLength={100} className="desk-input" value={name} onChange={e => change({ name: e.target.value })} /></label>
    <label className="grid gap-1 text-sm text-ink">{t`Skills (separate with commas)`}<input maxLength={800} className="desk-input" value={skills} onChange={e => change({ skills: e.target.value })} /></label>
    <label className="grid gap-1 text-sm text-ink">{t`Finder introduction`}<textarea maxLength={500} className="desk-input" value={intro} onChange={e => change({ intro: e.target.value })} /></label>
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink"><input type="checkbox" checked={seeking} onChange={e => change({ seeking: e.target.checked })} />{t`Show this team in the team finder.`}</label>
    <p className="text-sm text-muted">{t`Your introduction and chosen skills are visible to eligible participants. Keep private contact details out of your introduction.`}</p>
    <p role="status" className={team && edited ? "text-sm text-ink" : "sr-only"}>{team && edited ? t`You have unsaved changes.` : ""}</p>
    <ChangedElsewhereNote show={changedElsewhere && !pending} />
    <button className="desk-button-primary justify-self-start" disabled={pending} type="submit">{team ? t`Save team` : t`Create team`}</button>
  </form></Card>
}
