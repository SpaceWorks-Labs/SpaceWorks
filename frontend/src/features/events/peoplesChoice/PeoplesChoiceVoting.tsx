import { formatEventDateTime } from "../formatEventDateTime";
import { ph, t } from "@lingui/core/macro";
import { useState } from 'react';
import { Heart } from 'lucide-react';
import { ErrorBlock, ErrorText } from '../../../components/ui';
import { MemberAuthPanel } from '../../members/MemberAuthPanel';
import { sessionUnknownMessage } from '../../../lib/api/errors';
import { useSessionCheck } from '../../auth/sessionCheck';
import { PeoplesChoiceAward } from './PeoplesChoiceAward';
import { REFUSAL_COPY, useBallot, usePublicPeoplesChoice } from './api';

export type PeoplesChoiceSpace = { makerspaceId: number };

const VOTER_SESSION = { checking: 'restoring', in: 'authenticated', out: 'anonymous', unknown: 'unknown' } as const;
/** Restores a member session once, and only where People's choice is on (no refresh call otherwise). */
function useVoterSession(enabled: boolean) {
  const [answer, setAnswer] = useSessionCheck(undefined, { enabled, keepToken: true });
  const session = VOTER_SESSION[answer];
  return [session, (next: 'restoring' | 'authenticated') => setAnswer(next === 'restoring' ? 'checking' : 'in')] as const;
}

/** Everything the gallery needs for People's choice (#181): the public state, the member's ballot and the vote. */
export function usePeoplesChoiceVoting(slug: string, token: string, space: PeoplesChoiceSpace | undefined) {
  const pub = usePublicPeoplesChoice(slug, token, Boolean(space));
  const running = Boolean(pub.data && pub.data.state !== 'off');
  const [session, setSession] = useVoterSession(running);
  const signedIn = session === 'authenticated';
  const { ballot, vote } = useBallot(space && running && signedIn && pub.data ? { makerspaceId: space.makerspaceId, eventId: pub.data.event_id } : null);
  return { publicQuery: pub, ballotQuery: ballot, pub: running ? pub.data : undefined, session, setSession, ballot: ballot.data, ballotError: ballot.error, vote };
}
type VotingQueries = ReturnType<typeof usePeoplesChoiceVoting>;
export type PeoplesChoiceVoting = Omit<VotingQueries, "publicQuery" | "ballotQuery"> & { publicQuery?: VotingQueries["publicQuery"]; ballotQuery?: VotingQueries["ballotQuery"] };

/** The block above the gallery: the window, the member's ballot, sign-in, or the published award. */
export function PeoplesChoiceBanner({ voting, slug, projectHref }: { voting: PeoplesChoiceVoting; slug: string; projectHref?: (id: string) => string }) {
  const [signIn, setSignIn] = useState(false);
  const { pub, ballot } = voting;
  if (!pub) return null;
  if (pub.award) return <PeoplesChoiceAward award={pub.award} projectHref={projectHref} />;
  const audience = pub.audience === 'attendees' ? t`Checked-in attendees` : t`Signed-in members`;
  // line-web-02-r3 F4: the window in the event's zone, not the viewer's.
  const when = (value: string | null) => value ? formatEventDateTime(value, pub.timezone_name) : '';
  const timing = pub.state === 'scheduled' ? t`Voting opens ${ph({ when: when(pub.opens_at) })}.`
    : pub.state === 'open' ? (pub.closes_at ? t`Voting is open until ${ph({ when: when(pub.closes_at) })}.` : t`Voting is open.`)
      : t`Voting has closed. The result appears here once the organisers publish it.`;
  const notes = [ballot && !ballot.can_vote && ballot.refusal && ballot.refusal !== 'closed' ? REFUSAL_COPY[ballot.refusal] : null,
    ballot?.entry_public_id ? t`You have voted. Choose another project to change your vote.` : null].filter(Boolean);
  return <section className="grid gap-3 rounded-xl border border-line bg-panel p-5" aria-label={t`People's choice`}>
    <div className="flex items-start gap-3"><Heart className="mt-1 text-accent-ink" aria-hidden="true" /><div className="grid gap-1">
      <h2 className="title-section">{t`People’s choice`}</h2>
      <p className="text-sm">{timing} {pub.state !== 'closed' ? t`${audience} each get one vote for their favourite project, and can change it until voting closes.` : ''}</p>
      <p className="text-sm text-muted">{t`No counts are shown until the organisers publish the result. Judging is separate.`}</p></div></div>
    {pub.state === 'open' && voting.session === 'unknown' ? <ErrorText message={sessionUnknownMessage()} onRetry={() => voting.setSession('restoring')} /> : null}
    {pub.state === 'open' && voting.session === 'anonymous' ? (signIn
      ? <MemberAuthPanel embedded makerspaceSlug={slug} context={<p className="text-sm text-muted">{t`Sign in to vote.`}</p>}
        onAuthenticated={() => { setSignIn(false); voting.setSession('authenticated'); }} />
      : <button type="button" className="desk-button min-h-11 justify-self-start" onClick={() => setSignIn(true)}>{t`Sign in to vote`}</button>) : null}
    {/* line-web-02-r4 F3: one status node that exists before its text, so the change is announced. */}
    <p className={notes.length ? "text-sm" : "sr-only"} role="status">{notes.join(" ")}</p>
    <ErrorBlock error={voting.ballotError || voting.vote.error} />
  </section>;
}

/** The vote control on one gallery card; nothing when voting is not open to this member. */
export function VoteButton({ voting, entryId, title }: { voting: PeoplesChoiceVoting; entryId: string; title: string }) {
  const { ballot, vote } = voting;
  if (!voting.pub || voting.pub.state !== 'open' || !ballot) return null;
  if (ballot.own_entry_public_ids.includes(entryId)) return <p className="text-sm text-muted">{t`Your team’s project`}</p>;
  const chosen = ballot.entry_public_id === entryId;
  return <button type="button" className={chosen ? 'desk-button-primary min-h-11' : 'desk-button min-h-11'} aria-pressed={chosen}
    disabled={!ballot.can_vote || chosen || vote.isPending}
    onClick={() => vote.mutate({ entry: entryId, version: ballot.version })}>
    <Heart size={18} aria-hidden="true" />{chosen ? t`Your vote` : ballot.entry_public_id ? t`Move my vote here` : t`Vote`}{' '}
    <span className="sr-only">{t`for ${title}`}</span></button>;
}
