import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ActionControl, ConfirmDialog, Field, Modal } from "../../components/ui";
import { createProject, deleteProject, updateProject, useMyProjects, useProjectMutation } from "./api";
import { errorText } from "./errorText";
import { safeHref } from "./markdown";
import { ProjectMedia } from "./ProjectMedia";
import { ProjectTeam } from "./ProjectTeam";
import { emptyDraft, type ProjectDraft, type ProjectStatus, type ShowcaseProject } from "./types";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

const draftOf = (project: ShowcaseProject): ProjectDraft => ({
  title: project.title, subtitle: project.subtitle, description: project.description, tags: project.tags,
  links: project.links.map(link => ({ ...link })), public_visible: project.public_visible, status: project.status,
  started_on: project.started_on ?? "", finished_on: project.finished_on ?? "",
});

const MAX_TAGS = 10;
const parseTags = (text: string) => [...new Set(text.split(",").map(tag => tag.trim()).filter(Boolean))];

/** Create or edit one project. Images and teammates need a saved project, so they appear after the first save. */
export function ProjectEditorDialog({ project, selfId, onClose }: { project: ShowcaseProject | null; selfId: number | null; onClose: () => void }) {
  // The saved row is always read back from the list query, so image and teammate changes show up at once.
  const [savedId, setSavedId] = useState<number | null>(project?.id ?? null);
  const projects = useMyProjects();
  const live = (projects.data?.find(row => row.id === savedId) ?? (savedId === project?.id ? project : null)) as (ShowcaseProject & { id: number }) | null;
  const [draft, setDraft] = useState<ProjectDraft>(() => (project ? draftOf(project) : emptyDraft()));
  const [tagsText, setTagsText] = useState(() => draft.tags.join(", "));
  const snapshot = JSON.stringify([draft, tagsText]);
  const [savedSnapshot, setSavedSnapshot] = useState(snapshot);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const isOwner = !live || Boolean(live.is_owner);
  const published = isOwner ? draft.public_visible : Boolean(live?.public_visible);
  const save = useProjectMutation((next: ProjectDraft) => (savedId ? updateProject({ id: savedId, draft: next, includePublication: isOwner }) : createProject(next)));
  const remove = useProjectMutation(deleteProject);
  const edit = (changes: Partial<ProjectDraft>) => setDraft(current => ({ ...current, ...changes }));
  const linkProblem = draft.links.some(link => (link.url.trim() || link.label.trim()) && (!safeHref(link.url) || !link.label.trim()));
  const dateProblem = Boolean(draft.started_on && draft.finished_on && draft.finished_on < draft.started_on);
  const tagProblem = parseTags(tagsText).length > MAX_TAGS ? t`Use up to ${ph({ maximum: MAX_TAGS })} tags.` : undefined;
  const invalid = !draft.title.trim() || linkProblem || dateProblem || Boolean(tagProblem);
  // A blocked Save says why; link and date problems repeat the inline alert's own words. ActionControl keeps the
  // blocked button focusable, so the reason is heard on Tab, not skipped with the button (line-web-04a-r2 F6).
  const reason = !draft.title.trim() ? t`Add a project title to save.` : linkProblem ? t`Every link needs a label and an http or https address.`
    : dateProblem ? t`The end date cannot be before the start.` : tagProblem ?? "";
  const submit = () => save.mutate({ ...draft, tags: parseTags(tagsText) }, {
    onSuccess: result => {
      setSavedId((result as ShowcaseProject).id ?? null);
      setSavedSnapshot(snapshot);
    },
  });
  useUnsavedWork(snapshot !== savedSnapshot);
  const requestClose = () => {
    if (snapshot !== savedSnapshot) setConfirmDiscard(true);
    else onClose();
  };
  return <Modal open guardTyping={false} onClose={requestClose} size="xl" title={live ? t`Edit project` : t`New project`} busy={save.isPending}
    footer={<div className="flex flex-wrap justify-between gap-2">
      <div>{live && isOwner ? <button type="button" className="desk-button-danger" onClick={() => setConfirmDelete(true)}>{t`Delete project`}</button> : null}</div>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <button type="button" className="desk-button" disabled={save.isPending} onClick={requestClose}>{t`Close`}</button>
        <ActionControl primary action={{ label: live ? t`Save project` : t`Create project`, onClick: submit, disabled: invalid,
          disabledReason: reason || undefined, pending: save.isPending, pendingLabel: t`Saving…` }} /></div>
    </div>}>
    <div className="grid gap-4">
      <label className="grid gap-1 text-sm">{t`Project title`}<input className="desk-input" maxLength={200} value={draft.title} onChange={event => edit({ title: event.target.value })} /></label>
      <label className="grid gap-1 text-sm">{t`Project subtitle`}<input className="desk-input" maxLength={200} value={draft.subtitle} onChange={event => edit({ subtitle: event.target.value })} /></label>
      <label className="grid gap-1 text-sm">{t`Project description`}
        <textarea className="desk-input" rows={6} maxLength={10000} value={draft.description} onChange={event => edit({ description: event.target.value })} />
        <span className="text-xs text-muted">{t`Basic formatting: **bold**, *italic*, # headings, - lists and [links](https://example.com).`}</span></label>
      <Field label={t`Project tags`} hint={t`Separate them with commas, up to ${ph({ maximum: MAX_TAGS })}.`} error={tagProblem}><input className="desk-input" value={tagsText} onChange={event => setTagsText(event.target.value)} /></Field>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="grid gap-1 text-sm">{t`Status`}
          <select className="desk-input" value={draft.status} onChange={event => edit({ status: event.target.value as ProjectStatus })}>
            <option value="in_progress">{t`In progress`}</option><option value="completed">{t`Completed`}</option><option value="paused">{t`Paused`}</option></select></label>
        <label className="grid gap-1 text-sm">{t`Started on`}<input type="date" className="desk-input" value={draft.started_on} onChange={event => edit({ started_on: event.target.value })} /></label>
        <label className="grid gap-1 text-sm">{t`Finished on`}<input type="date" className="desk-input" value={draft.finished_on} onChange={event => edit({ finished_on: event.target.value })} /></label>
      </div>
      {dateProblem ? <p role="alert" className="text-sm text-danger">{t`The end date cannot be before the start.`}</p> : null}
      <fieldset className="grid gap-2"><legend className="text-sm font-semibold text-ink">{t`Links`}</legend>
        {draft.links.map((link, index) => <div key={index} className="flex flex-col gap-2 sm:flex-row">
          <input className="desk-input sm:w-44" aria-label={t`Link label`} placeholder={t`Label`} maxLength={60} value={link.label}
            onChange={event => edit({ links: draft.links.map((row, at) => at === index ? { ...row, label: event.target.value } : row) })} />
          <input className="desk-input flex-1" aria-label={t`Link URL`} placeholder="https://" value={link.url}
            onChange={event => edit({ links: draft.links.map((row, at) => at === index ? { ...row, url: event.target.value } : row) })} />
          <button type="button" className="desk-button-ghost" onClick={() => edit({ links: draft.links.filter((_, at) => at !== index) })}>{t`Remove link ${ph({ number: index + 1 })}`}</button>
        </div>)}
        {linkProblem ? <p role="alert" className="text-sm text-danger">{t`Every link needs a label and an http or https address.`}</p> : null}
        {draft.links.length < 10 ? <div><button type="button" className="desk-button-ghost" onClick={() => edit({ links: [...draft.links, { label: "", url: "" }] })}>{t`Add link`}</button></div> : null}
      </fieldset>
      <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="checkbox" className="h-5 w-5" checked={published} disabled={!isOwner} onChange={event => edit({ public_visible: event.target.checked })} />
        {t`Published: show this project on my profile and in space galleries`}</label>
      {!isOwner ? <p className="text-xs text-muted">{t`Only the project owner can change whether it is published.`}</p> : null}
      {!published ? <p className="text-xs text-muted">{t`A draft is visible only to you and your teammates.`}</p> : null}
      {save.error ? <p role="alert" className="text-sm text-danger">{errorText(save.error)}</p> : null}
      {save.isSuccess && snapshot === savedSnapshot ? <LiveStatus className="text-sm text-success-ink">{t`Project saved.`}</LiveStatus> : null}
      {live ? <>
        <ProjectMedia project={live} />
        <ProjectTeam project={live} selfId={selfId} onLeft={onClose} />
      </> : <p className="text-xs text-muted">{t`Save the project to add images and teammates.`}</p>}
    </div>
    <ConfirmDialog open={confirmDiscard} tone="danger" safePrimary title={t`Discard your changes?`}
      message={t`Unsaved changes to this project will be lost.`} confirmLabel={t`Discard`} cancelLabel={t`Keep editing`}
      onCancel={() => setConfirmDiscard(false)} onConfirm={onClose} />
    <ConfirmDialog open={confirmDelete} tone="danger" title={t`Delete this project?`} message={t`It disappears from your profile and from every teammate's profile. This cannot be undone.`}
      confirmLabel={t`Delete project`} pending={remove.isPending} error={remove.error ? new Error(errorText(remove.error)) : undefined} onCancel={() => setConfirmDelete(false)}
      onConfirm={() => live && remove.mutate(live.id, { onSuccess: onClose })} />
  </Modal>;
}
