import { ph, t } from "@lingui/core/macro";
import { formatEventDateTime } from "../formatEventDateTime";
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { Page, PublicProfile, Team } from './types'
import { LogoLoader } from "../../../components/LogoLoader";
import { ErrorBlock, PagePager } from "../../../components/ui";
import { useUnsavedWork } from '../../../lib/unsavedWork'
import { useStepBackPage } from '../../../lib/useStepBackPage'

type Comment = { id: number; body: string; created_at: string; member_id?: number; is_mine?: boolean; profile?: PublicProfile | null }

/** "You", the teammate's public name, or the same "Teammate 2" that the roster above shows for a private profile. */
function authorName(comment: Comment, team: Team) {
  if (comment.is_mine) return t`You`
  if (comment.profile?.display_name) return comment.profile.display_name
  const place = (team.members ?? []).findIndex(member => member.member_id === comment.member_id)
  return place < 0 ? t`Former teammate` : t`Teammate ${ph({ ordinal: place + 1 })}`
}

export function TeamComments({ base, team, pending, timeZone, onSend }: { base: string; team: Team; pending: boolean; timeZone?: string
  onSend: (body: string, onDone: () => void) => void }) {
  const [body, setBody] = useState(''), [page, setPage] = useState(1)
  useUnsavedWork(body !== '')
  const comments = useQuery({ queryKey: ['team-comments', base, team.id, page],
    queryFn: async () => {
      const { memberRequest } = await import('../../../lib/api')
      return memberRequest<Page<Comment>>(base.slice('/api/v1'.length) + '/teams/' + team.id + '/comments/?page=' + page)
    }, staleTime: 0, gcTime: 0, retry: false })
  useStepBackPage(comments, page, setPage)
  return <section className="grid gap-3" aria-label={t`Team conversation`}><h2 className="title-section">{t`Team conversation`}</h2>
    {comments.isPending ? <LogoLoader label={t`Loading comments…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock error={comments.error} onRetry={() => { void comments.refetch() }} />
    {comments.isSuccess && (comments.data.results.length ? <ol className="grid gap-3">{comments.data.results.map(comment => <li key={comment.id} className="rounded-xl border border-line bg-panel p-3">
      <p className="text-sm font-semibold text-ink">{authorName(comment, team)}</p>
      <p className="whitespace-pre-wrap break-words text-sm text-ink">{comment.body}</p><time className="text-xs text-muted" dateTime={comment.created_at}>{formatEventDateTime(comment.created_at, timeZone)}</time></li>)}</ol> : <p className="text-sm text-muted">{t`No messages yet`}</p>)}
    <PagePager page={page} setPage={setPage} count={comments.data?.count} next={comments.data?.next} />
    <form className="grid gap-2" onSubmit={event => { event.preventDefault(); onSend(body, () => setBody('')) }}>
      <label className="grid gap-1 text-sm text-ink">{t`Message your team`}<textarea required className="desk-input" maxLength={2000} value={body} onChange={e => setBody(e.target.value)} /></label>
      <button className="desk-button justify-self-start" type="submit" disabled={pending || !body.trim()}>{t`Post comment`}</button>
    </form><p className="text-xs text-muted">{t`Only current team members can read this conversation.`}</p>
  </section>
}
