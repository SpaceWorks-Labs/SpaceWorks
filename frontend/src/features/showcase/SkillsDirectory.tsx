import { t } from "@lingui/core/macro";
import { useId, useState } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { Avatar, EmptyState, ErrorBlock } from "../../components/ui";
import { Pagination } from "../../components/ui/Pagination";
import { RouteLink } from "../../components/ui/RouteLink";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useSkillDirectory, useSkillSuggestions } from "./api";
import { PAGE_SIZE, type DirectoryMember, type SkillFacet } from "./types";
import { useStepBackPage } from "../../lib/useStepBackPage";

export const levelLabel = (level: number) => level >= 3 ? t`Can teach` : level === 2 ? t`Proficient` : t`Learning`;

export function MemberSkillRow({ member, extra }: { member: DirectoryMember; extra?: (skill: DirectoryMember["skills"][number]) => React.ReactNode }) {
  return <div className="flex flex-wrap items-start gap-3">
    {member.avatar_url ? <img src={member.avatar_url} alt="" className="h-10 w-10 rounded-full border border-line object-cover" />
      : <Avatar name={member.display_name} seed={String(member.membership_id)} />}
    <div className="grid min-w-0 flex-1 gap-1">
      {member.handle ? <RouteLink href={`/@${member.handle}`} className="break-words font-semibold text-accent-ink underline-offset-2 hover:underline">{member.display_name}</RouteLink>
        : <span className="break-words font-semibold text-ink">{member.display_name}</span>}
      <ul className="flex flex-wrap gap-2">{member.skills.map(skill => <li key={skill.name} className="flex items-center gap-2">
        <span className="chip">{skill.name} · {levelLabel(skill.level)}</span>{extra?.(skill)}</li>)}</ul>
    </div>
  </div>;
}

/** Find members by what they say they can do. Self-declared: nothing here is verified or endorsed. */
export function SkillsDirectory({ makerspaceId }: { makerspaceId: number }) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [skill, setSkill] = useState("");
  const [level, setLevel] = useState("");
  const [page, setPage] = useState(1);
  const listId = useId();
  const directory = useSkillDirectory(makerspaceId, { q, skill, level, page });
  useStepBackPage(directory, page, setPage);
  const suggestionQuery = useDebouncedValue(text.trim());
  const suggestions = useSkillSuggestions(makerspaceId, suggestionQuery);
  const refine = (apply: () => void) => { apply(); setPage(1); };
  const facets: SkillFacet[] = directory.data?.facets ?? [];
  return <section className="desk-panel grid gap-4 p-5" aria-label={t`Skills directory`}>
    <div><h2 className="title-panel">{t`Skills directory`}</h2>
      <p className="mt-1 text-sm text-muted">{t`Skills are what members say they can do. Find someone to learn from, or to build with.`}</p></div>
    <form className="flex flex-wrap items-end gap-3" role="search" onSubmit={event => { event.preventDefault(); refine(() => { setQ(text.trim()); setSkill(""); }); }}>
      <label className="grid gap-1 text-sm">{t`Search skills or people`}
        <input className="desk-input" list={listId} value={text} onChange={event => setText(event.target.value)} />
        <datalist id={listId}>{(suggestions.data?.results ?? []).map(name => <option key={name} value={name} />)}</datalist></label>
      <label className="grid gap-1 text-sm">{t`Level`}
        <select className="desk-input" value={level} onChange={event => refine(() => setLevel(event.target.value))}>
          <option value="">{t`Any level`}</option><option value="1">{t`Learning`}</option><option value="2">{t`Proficient`}</option><option value="3">{t`Can teach`}</option></select></label>
      <button type="submit" className="desk-button">{t`Search`}</button>
    </form>
    {facets.length ? <ul aria-label={t`Popular skills`} className="flex flex-wrap gap-2">{facets.slice(0, 12).map(facet => <li key={facet.key}>
      <button type="button" className="chip" aria-pressed={skill === facet.key} onClick={() => refine(() => { setSkill(skill === facet.key ? "" : facet.key); setQ(""); setText(""); })}>
        {facet.name} ({facet.members})</button></li>)}</ul> : null}
    {directory.isLoading ? <LogoLoader label={t`Loading skills…`} size={48} className="min-h-16 py-3" /> : null}
    {directory.error ? <ErrorBlock error={directory.error} onRetry={() => { void directory.refetch(); }} /> : null}
    {directory.data && !directory.data.results.length ? <EmptyState message={q || skill || level ? t`No one matches. Try another skill or level.` : t`No one has listed a skill yet.`} /> : null}
    {directory.data?.results.length ? <ul className="grid gap-4">{directory.data.results.map(member => <li key={member.membership_id}><MemberSkillRow member={member} /></li>)}</ul> : null}
    {directory.data ? <Pagination page={page} totalPages={Math.ceil(directory.data.count / PAGE_SIZE)} onChange={setPage} count={directory.data.count} pageSize={PAGE_SIZE} /> : null}
  </section>;
}
