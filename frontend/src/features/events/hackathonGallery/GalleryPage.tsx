import { QueryErrors } from "../../../components/ui/QueryErrors";
import { t } from "@lingui/core/macro";
import { useState, type ReactNode } from 'react';
import { ListLayout, PublicDetailLayout } from '../../../components/layouts';
import { GalleryCard } from './GalleryCard';
import { isGallerySearching, usePublicGallery, type GallerySearch } from './api';
import { GallerySearchBar } from './GallerySearchBar';
import { PeoplesChoiceBanner, VoteButton, usePeoplesChoiceVoting, type PeoplesChoiceSpace } from '../peoplesChoice/PeoplesChoiceVoting';
import type { GalleryAsset, GalleryEntry, GalleryFieldFilter, Page } from './types';
import { isRetryable } from "../../../lib/api/errors";

export function GalleryPage({ makerspaceSlug, publicToken, eventTitle, entryPublicId, onDownload, projectHref, renderMemberCard, peoplesChoice }: {
  makerspaceSlug: string; publicToken: string; /** The event's name; absent until it has loaded. */ eventTitle?: string; entryPublicId?: string;
  /** Set when the space has `events.peoples_choice` on (#181). */
  peoplesChoice?: PeoplesChoiceSpace;
  onDownload: (asset: GalleryAsset) => Promise<void>; projectHref: (id: string) => string;
  renderMemberCard: (member: GalleryEntry['members'][number]) => ReactNode;
}) {
  const [page, setPage] = useState(1); const [search, setSearch] = useState<GallerySearch>({});
  const query = usePublicGallery(makerspaceSlug, publicToken, page, entryPublicId, search);
  const voting = usePeoplesChoiceVoting(makerspaceSlug, publicToken, peoplesChoice);
  const vote = (entry: GalleryEntry) => <VoteButton voting={voting} entryId={entry.public_id} title={entry.title} />;
  const searching = isGallerySearching(search);
  const [cleared, setCleared] = useState(0); // a new key empties the search box as well
  const clear = () => { setSearch({}); setPage(1); setCleared(count => count + 1); };
  // S7: keep the last field filters the server offered, so the controls stay put while a filtered page loads.
  const [fieldFilters, setFieldFilters] = useState<GalleryFieldFilter[]>([]);
  const offered = query.data && 'filters' in query.data ? query.data.filters : null;
  if (offered && offered !== fieldFilters) setFieldFilters(offered);
  const state = { status: query.isLoading ? 'loading' as const : query.isError ? 'error' as const : 'ready' as const,
    error: query.error?.message, onRetry: isRetryable(query.error) ? () => { void query.refetch(); if (voting.publicQuery.error && isRetryable(voting.publicQuery.error)) void voting.publicQuery.refetch(); } : undefined };
  if (entryPublicId) {
    const entry = query.data && 'public_id' in query.data ? query.data as GalleryEntry : null;
    return <><QueryErrors queries={[voting.publicQuery, voting.ballotQuery]} /><PublicDetailLayout title={entry?.title ?? eventTitle ?? t`Project`} tagline={t`Made at the shared bench`} state={state}
      sections={entry && !query.isError ? [{ id: 'project', label: t`The project`, content: <GalleryCard entry={entry} onDownload={onDownload} renderMemberCard={renderMemberCard} action={vote(entry)} /> }] : []}
      actionCard={{ title: t`Project record`, state: 'done', summary: t`Published with the team’s consent.`,
        doneContent: t`File access follows current consent and the event’s retention deadline.`, mobileBar: { summary: eventTitle ?? t`Project`, label: t`Project record` } }} /></>;
  }
  const data = query.data && 'results' in query.data ? query.data as Page<GalleryEntry> : null;
  return <><QueryErrors queries={[voting.publicQuery, voting.ballotQuery]} /><ListLayout header={{ title: eventTitle ? t`${eventTitle} projects` : t`Projects`, subtitle: t`Projects shared by their teams.` }}
    state={searching && query.isError ? { status: 'ready' } : state}
    filters={{ toolbar: <div className="grid gap-4"><PeoplesChoiceBanner voting={voting} slug={makerspaceSlug} projectHref={projectHref} />
      <GallerySearchBar key={cleared} value={search} filters={fieldFilters} unavailable={searching && query.isError} onChange={next => { setSearch(next); setPage(1); }} /></div> }}
    empty={{ message: t`No projects are public yet.` }} filtered={searching}
    filteredEmpty={{ message: t`No projects match this search.`, action: { label: t`Clear search`, onClick: clear } }}
    isEmpty={query.isSuccess && !data?.count}
    pagination={{ page, pageSize: 24, count: data?.count ?? 0, onChange: setPage,
      query: { data: data ?? undefined, error: query.error, isSuccess: query.isSuccess && data !== null } }} body={{ kind: 'rows', rows: <>
      {!query.isError && data?.results.map(entry => <GalleryCard key={entry.public_id} entry={entry} href={projectHref(entry.public_id)} onDownload={onDownload} renderMemberCard={renderMemberCard} action={vote(entry)} />)}
    </> }} /></>;
}
