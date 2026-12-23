import { ph, plural, t } from "@lingui/core/macro";
import type { DecisionSelection } from './types'

export type DecisionOutcome = DecisionSelection['outcome']
export type NamedDecision = { key: string; outcome: DecisionOutcome; name: string }

export const OUTCOMES: DecisionOutcome[] = ['offer', 'waitlist', 'reject']
export const outcomeLabel = (outcome: DecisionOutcome) => outcome === 'offer' ? t`Offer` : outcome === 'waitlist' ? t`Waitlist` : t`Reject`

const groupTitle = (outcome: DecisionOutcome, count: number) => outcome === 'offer' ? plural(ph({ offers: count }), { one: '# offer', other: '# offers' })
  : outcome === 'waitlist' ? plural(ph({ waitlisted: count }), { one: '# waitlist place', other: '# waitlist places' })
  : plural(ph({ rejected: count }), { one: '# rejection', other: '# rejections' })

/** Who gets which decision, counted and named: shown before staging and again before the release that cannot be recalled. */
export function DecisionSummary({ rows }: { rows: NamedDecision[] }) {
  if (!rows.length) return null
  return <ul className="grid gap-2 text-sm text-ink" aria-label={t`Decisions by outcome`}>{OUTCOMES.map(outcome => {
    const group = rows.filter(row => row.outcome === outcome)
    return group.length ? <li key={outcome}><p className="font-semibold">{groupTitle(outcome, group.length)}</p>
      <ul className="max-h-40 overflow-y-auto text-muted">{group.map(row => <li key={row.key} className="break-words">{row.name}</li>)}</ul></li> : null
  })}</ul>
}
