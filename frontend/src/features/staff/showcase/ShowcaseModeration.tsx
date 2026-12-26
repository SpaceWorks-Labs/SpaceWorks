import { t } from "@lingui/core/macro";
import { useState } from "react";

import { LogoLoader } from "../../../components/LogoLoader";
import { EmptyState, ErrorBlock, Modal } from "../../../components/ui";
import { Pagination } from "../../../components/ui/Pagination";
import { useHideMutations, useHideReason, useStaffProjects, useStaffSkills, type HideTarget } from "../../showcase/api";
import { errorText } from "../../showcase/errorText";
import { ProjectCard } from "../../showcase/ProjectCard";
import { MemberSkillRow } from "../../showcase/SkillsDirectory";
import { PAGE_SIZE } from "../../showcase/types";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { useUnsavedWork } from "../../../lib/unsavedWork";

/** Hide (and restore) an abusive skill or project in THIS space's lists. The member's own profile is never changed. */
export function ShowcaseModeration({ makerspaceId }: { makerspaceId: number }) {
  const [kind, setKind] = useState<"skills" | "projects">("skills");
  const [q, setQ] = useState("");
  const [text, setText] = useState("");
  const [page, setPage] = useState(1);
  const [reason, setReason] = useState("");
  useUnsavedWork(Boolean(reason.trim()));
  const [selectedHide, setSelectedHide] = useState<number>();
  const hideReason = useHideReason(makerspaceId, selectedHide);
  const skills = useStaffSkills(makerspaceId, q, page, kind === "skills");
  const projects = useStaffProjects(makerspaceId, q, page, kind === "projects");
  const { hide, restore } = useHideMutations(makerspaceId);
  const query = kind === "skills" ? skills : projects;
  useStepBackPage(query, page, setPage);
  const count = query.data?.count ?? 0;
  const act = (target: HideTarget) => hide.mutate({ ...target, ...(reason.trim() ? { reason: reason.trim() } : {}) }, {
    onSuccess: () => setReason(current => current === reason ? "" : current),
  });
  const toggle = (hidden: boolean | undefined, hideId: number | undefined, target: HideTarget, label: string) => hidden
    ? (hideId != null ? <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" onClick={() => setSelectedHide(hideId)}>{t`View hide reason for ${label}`}</button>
      <button type="button" className="desk-button" disabled={restore.isPending} onClick={() => restore.mutate(hideId)}>{t`Restore ${label}`}</button>
    </div> : <span className="chip">{t`Hidden`}</span>)
    : <button type="button" className="desk-button-danger" disabled={hide.isPending} onClick={() => act(target)}>{t`Hide ${label}`}</button>;
  return <section className="desk-panel grid gap-4 p-5" aria-label={t`Skills and projects moderation`}>
    <div><h2 className="title-panel">{t`Skills and projects`}</h2>
      <p className="mt-1 text-sm text-muted">{t`Hide an abusive skill or project from this space's directory and gallery. The member's own profile is not changed, and every hide is recorded in the audit log.`}</p></div>
    <div role="group" aria-label={t`Moderation lists`} className="flex gap-2">
      <button type="button" aria-pressed={kind === "skills"} className={kind === "skills" ? "desk-button-primary" : "desk-button"} onClick={() => { setKind("skills"); setPage(1); }}>{t`Skills`}</button>
      <button type="button" aria-pressed={kind === "projects"} className={kind === "projects" ? "desk-button-primary" : "desk-button"} onClick={() => { setKind("projects"); setPage(1); }}>{t`Projects`}</button>
    </div>
    <div className="flex flex-wrap items-end gap-3">
      <form className="flex items-end gap-2" role="search" onSubmit={event => { event.preventDefault(); setQ(text.trim()); setPage(1); }}>
        <label className="grid gap-1 text-sm">{t`Search`}<input className="desk-input" value={text} onChange={event => setText(event.target.value)} /></label>
        <button type="submit" className="desk-button">{t`Search`}</button></form>
      <label className="grid gap-1 text-sm">{t`Reason (optional)`}<input className="desk-input" maxLength={300} value={reason} onChange={event => setReason(event.target.value)} /></label>
    </div>
    {query.isLoading ? <LogoLoader label={t`Loading…`} size={48} className="min-h-16 py-3" /> : null}
    {query.error ? <ErrorBlock error={query.error} onRetry={() => { void query.refetch(); }} /> : null}
    {hide.error || restore.error ? <p role="alert" className="text-sm text-danger">{errorText(hide.error ?? restore.error)}</p> : null}
    {query.data && !count ? <EmptyState message={t`Nothing to moderate here.`} /> : null}
    {kind === "skills" && skills.data?.results.length ? <ul className="grid gap-4">{skills.data.results.map(member => <li key={member.membership_id}>
      <MemberSkillRow member={member} extra={skill => toggle(skill.hidden, skill.hide_id, { kind: "skill", membership_id: member.membership_id, skill_key: skill.key ?? skill.name }, skill.name)} /></li>)}</ul> : null}
    {kind === "projects" && projects.data?.results.length ? <ul className="grid gap-4 md:grid-cols-2">{projects.data.results.map(project => <li key={project.id} className="min-w-0">
      <ProjectCard project={project} badges={project.hidden ? <span className="chip">{t`Hidden`}</span> : null}
        actions={<div>{toggle(project.hidden, project.hide_id, { kind: "project", project_id: project.id! }, project.title)}</div>} /></li>)}</ul> : null}
    <Pagination page={page} totalPages={Math.ceil(count / PAGE_SIZE)} onChange={setPage} count={count} pageSize={PAGE_SIZE} />
    <Modal open={selectedHide !== undefined} onClose={() => setSelectedHide(undefined)} title={t`Hide reason`}>
      {hideReason.isLoading ? <LogoLoader label={t`Loading hide reason…`} size={48} /> : null}
      {hideReason.error ? <ErrorBlock error={hideReason.error} onRetry={() => { void hideReason.refetch(); }} /> : null}
      {hideReason.data ? <p className="whitespace-pre-wrap break-words">{hideReason.data.reason || t`No reason was recorded.`}</p> : null}
    </Modal>
  </section>;
}
