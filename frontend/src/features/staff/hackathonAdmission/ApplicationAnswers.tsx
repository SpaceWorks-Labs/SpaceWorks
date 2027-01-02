import { t } from "@lingui/core/macro";
import type { ReviewApplication } from './types'

/** What the applicant wrote. The server already left out identifying answers when the review is blind. */
export function ApplicationAnswers({ application }: { application: ReviewApplication }) {
  return <dl className="mt-4 grid gap-3">{application.answers.map(answer => <div key={answer.id}><dt className="text-sm font-semibold text-ink">{answer.label}</dt>
    <dd className="whitespace-pre-wrap break-words text-sm text-ink">{answer.display_labels?.length ? answer.display_labels.join(', ') : typeof answer.value === 'string' ? answer.value : Array.isArray(answer.value) ? answer.value.map(String).join(', ')
      : typeof answer.value === 'boolean' ? (answer.value ? t`Yes` : t`No`) : answer.value == null ? '—' : JSON.stringify(answer.value)}</dd></div>)}</dl>
}
