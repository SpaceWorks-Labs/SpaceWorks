import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { EmptyState, ErrorBlock } from "../../components/ui";
import { useMyProjects } from "./api";
import { ProjectCard } from "./ProjectCard";
import { ProjectEditorDialog } from "./ProjectEditorDialog";
import { ProjectNotices } from "./ProjectNotices";
import type { ShowcaseProject } from "./types";

/** The caller's projects (owned and joined, drafts included), each opening the editor. `selfId` is the caller's account id. */
export function MyProjects({ selfId }: { selfId: number | null }) {
  const projects = useMyProjects();
  const [editing, setEditing] = useState<ShowcaseProject | "new" | null>(null);
  if (projects.isLoading) return <LogoLoader label={t`Loading your projects…`} size={48} className="min-h-16 py-3" />;
  if (projects.error) return <ErrorBlock error={projects.error} onRetry={() => { void projects.refetch(); }} />;
  const rows = projects.data ?? [];
  const view = (id: number) => { const found = rows.find(project => project.id === id); if (found) setEditing(found); };
  return <div className="grid gap-3">
    <ProjectNotices selfId={selfId} onView={view} />
    {rows.length === 0 ? <EmptyState message={t`You have no projects yet.`} /> : <ul className="grid gap-4 md:grid-cols-2">{rows.map(project => <li key={project.id} className="min-w-0">
      <ProjectCard project={project}
        badges={<>{!project.public_visible ? <span className="chip">{t`Draft`}</span> : null}{project.is_owner === false ? <span className="chip">{t`Teammate`}</span> : null}</>}
        actions={<div><button type="button" className="desk-button" onClick={() => setEditing(project)}>{t`Edit ${ph({ projectTitle: project.title })}`}</button></div>} />
    </li>)}</ul>}
    <div><button type="button" className="desk-button-ghost" onClick={() => setEditing("new")}>{t`Add a project`}</button></div>
    {editing ? <ProjectEditorDialog key={editing === "new" ? "new" : editing.id} project={editing === "new" ? null : editing} selfId={selfId} onClose={() => setEditing(null)} /> : null}
  </div>;
}
