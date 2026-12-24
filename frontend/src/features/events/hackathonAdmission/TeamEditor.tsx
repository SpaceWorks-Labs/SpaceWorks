import { t } from "@lingui/core/macro";
import { useEffect, useState } from 'react'
import { Card } from '../../../components/ui'
import type { Team } from './types'
import { useUnsavedWork } from '../../../lib/unsavedWork'

export function TeamEditor({ team, pending, onSave }: { team?: Team; pending: boolean
  onSave: (body: Record<string, unknown>, onDone: () => void) => void }) {
  const [name, setName] = useState(team?.name ?? '')
  const [intro, setIntro] = useState(team?.finder_intro ?? '')
  const [skills, setSkills] = useState(team?.skills.join(', ') ?? '')
  const [seeking, setSeeking] = useState(team?.seeking_members ?? false)
  // screens-05 F7: a newer team from the server refreshes the form only while nothing typed here would be lost.
  const [dirty, setDirty] = useState(false)
  useUnsavedWork(dirty)
  useEffect(() => {
    if (dirty || !team) return
    setName(team.name); setIntro(team.finder_intro); setSkills(team.skills.join(', ')); setSeeking(team.seeking_members)
  }, [team, dirty])
  return <Card><form className="grid gap-4" onChange={() => setDirty(true)} onSubmit={event => { event.preventDefault(); onSave({
    expected_version: team?.version ?? 0, name, finder_intro: intro,
    skills: skills.split(',').map(s => s.trim()).filter(Boolean), seeking_members: seeking }, () => setDirty(false)) }}>
    <label className="grid gap-1 text-sm text-ink">{t`Team name`}<input required maxLength={100} className="desk-input" value={name} onChange={e => setName(e.target.value)} /></label>
    <label className="grid gap-1 text-sm text-ink">{t`Skills (separate with commas)`}<input maxLength={800} className="desk-input" value={skills} onChange={e => setSkills(e.target.value)} /></label>
    <label className="grid gap-1 text-sm text-ink">{t`Finder introduction`}<textarea maxLength={500} className="desk-input" value={intro} onChange={e => setIntro(e.target.value)} /></label>
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink"><input type="checkbox" checked={seeking} onChange={e => setSeeking(e.target.checked)} />{t`Show this team in the team finder.`}</label>
    <p className="text-sm text-muted">{t`Your introduction and chosen skills are visible to eligible participants. Keep private contact details out of your introduction.`}</p>
    <p role="status" className={team && dirty ? "text-sm text-ink" : "sr-only"}>{team && dirty ? t`You have unsaved changes.` : ""}</p>
    <button className="desk-button-primary justify-self-start" disabled={pending} type="submit">{team ? t`Save team` : t`Create team`}</button>
  </form></Card>
}
