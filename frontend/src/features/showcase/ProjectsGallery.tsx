import { t } from "@lingui/core/macro";
import { useState } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { EmptyState, ErrorBlock } from "../../components/ui";
import { Pagination } from "../../components/ui/Pagination";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { useProjectGallery } from "./api";
import { ProjectCard } from "./ProjectCard";
import { PAGE_SIZE } from "./types";
import { useStepBackPage } from "../../lib/useStepBackPage";

/** Published projects of this space's members. Drafts, hidden profiles and staff-hidden projects never appear. */
export function ProjectsGallery({ makerspaceId }: { makerspaceId: number }) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [tagText, setTagText] = useState("");
  const tag = useDebouncedValue(tagText.trim());
  const [appliedTag, setAppliedTag] = useState(tag);
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  if (appliedTag !== tag) {
    setAppliedTag(tag);
    setPage(1);
  }
  const gallery = useProjectGallery(makerspaceId, { q, tag, status, page });
  useStepBackPage(gallery, page, setPage);
  const filtered = Boolean(q || tag || status);
  return <section className="desk-panel grid gap-4 p-5" aria-label={t`Projects gallery`}>
    <div><h2 className="title-panel">{t`Projects gallery`}</h2>
      <p className="mt-1 text-sm text-muted">{t`What members of this space are building.`}</p></div>
    <form className="flex flex-wrap items-end gap-3" role="search" onSubmit={event => { event.preventDefault(); setQ(text.trim()); setPage(1); }}>
      <label className="grid gap-1 text-sm">{t`Search projects`}<input className="desk-input" value={text} onChange={event => setText(event.target.value)} /></label>
      <label className="grid gap-1 text-sm">{t`Tag`}<input className="desk-input" value={tagText} onChange={event => setTagText(event.target.value)} /></label>
      <label className="grid gap-1 text-sm">{t`Status`}
        <select className="desk-input" value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}>
          <option value="">{t`Any status`}</option><option value="in_progress">{t`In progress`}</option><option value="completed">{t`Completed`}</option><option value="paused">{t`Paused`}</option></select></label>
      <button type="submit" className="desk-button">{t`Search`}</button>
    </form>
    {gallery.isLoading ? <LogoLoader label={t`Loading projects…`} size={48} className="min-h-16 py-3" /> : null}
    {gallery.error ? <ErrorBlock error={gallery.error} onRetry={() => { void gallery.refetch(); }} /> : null}
    {gallery.data && !gallery.data.results.length ? <EmptyState message={filtered ? t`No projects match. Try other filters.` : t`No projects have been shared yet.`} /> : null}
    {gallery.data?.results.length ? <ul className="grid gap-4 md:grid-cols-2">{gallery.data.results.map(project => <li key={project.id} className="min-w-0">
      <ProjectCard project={project} activeTag={tag} onTag={value => setTagText(tag === value ? "" : value)} />
    </li>)}</ul> : null}
    {gallery.data ? <Pagination page={page} totalPages={Math.ceil(gallery.data.count / PAGE_SIZE)} onChange={setPage} count={gallery.data.count} pageSize={PAGE_SIZE} /> : null}
  </section>;
}
