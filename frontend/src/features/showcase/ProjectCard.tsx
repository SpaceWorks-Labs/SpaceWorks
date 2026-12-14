import { t } from "@lingui/core/macro";
import type { ReactNode } from "react";

import { RouteLink } from "../../components/ui/RouteLink";
import { formatDate } from "../../lib/format";
import { safeHref } from "./markdown";
import { SafeMarkdown } from "./SafeMarkdown";
import type { ProjectPerson, ProjectStatus } from "./types";

/** The fields every surface (profile, public card, gallery, staff list) can supply; the newer ones are optional. */
export type ProjectView = {
  id?: number; title: string; subtitle?: string; description?: string; tags?: string[];
  links?: { label?: string; kind?: string; url: string }[];
  status?: ProjectStatus; started_on?: string | null; finished_on?: string | null;
  image_url?: string | null; gallery?: { image_url: string; caption: string }[];
  owner?: ProjectPerson | null; teammates?: ProjectPerson[];
};

export const statusLabel = (status?: ProjectStatus) =>
  status === "completed" ? t`Completed` : status === "paused" ? t`Paused` : status === "in_progress" ? t`In progress` : "";

const day = (value?: string | null) => value ? formatDate(value, { dateStyle: "medium", timeZone: "UTC" }) : "";

function dates(project: ProjectView) {
  const start = day(project.started_on);
  const end = day(project.finished_on);
  if (start && end) return t`${start} to ${end}`;
  if (start) return t`Started ${start}`;
  return end ? t`Finished ${end}` : "";
}

function Person({ person }: { person: ProjectPerson }) {
  return person.handle
    ? <RouteLink href={`/@${person.handle}`} className="font-semibold text-accent-ink underline-offset-2 hover:underline">{person.display_name}</RouteLink>
    : <span className="font-semibold text-ink">{person.display_name}</span>;
}

/** One project, read-only. `badges` and `actions` are the surface's own chips and buttons. */
/** `plainLinks` drops the decorative arrow from link names (the public card names links by their label alone). */
export function ProjectCard({ project, badges, actions, plainLinks = false, onTag, activeTag }: {
  project: ProjectView; badges?: ReactNode; actions?: ReactNode; plainLinks?: boolean;
  onTag?: (tag: string) => void; activeTag?: string;
}) {
  const links = (project.links ?? []).flatMap(link => {
    const href = safeHref(link.url);
    return href ? [{ href, label: link.label || link.kind || new URL(href).hostname }] : [];
  });
  const people = [...(project.owner ? [project.owner] : []), ...(project.teammates ?? [])];
  const range = dates(project);
  return <article className="desk-panel grid content-start gap-3 p-4">
    {project.image_url ? <img src={project.image_url} alt="" loading="lazy" decoding="async" className="aspect-video w-full rounded-lg bg-hover object-cover" /> : null}
    <div>
      <h3 className="title-section break-words">{project.title}</h3>
      {project.subtitle ? <p className="font-semibold text-muted">{project.subtitle}</p> : null}
      <div className="mt-1 flex flex-wrap items-center gap-2">
        {project.status ? <span className="chip">{statusLabel(project.status)}</span> : null}
        {range ? <span className="text-sm text-muted">{range}</span> : null}
        {badges}
      </div>
    </div>
    <SafeMarkdown source={project.description ?? ""} />
    {project.tags?.length ? <ul aria-label={t`Tags`} className="flex flex-wrap gap-2">{project.tags.map(tag => <li key={tag}>
      {onTag ? <button type="button" className={activeTag === tag ? "desk-button-primary" : "desk-button"}
        aria-pressed={activeTag === tag} onClick={() => onTag(tag)}>{tag}</button> : <span className="chip">{tag}</span>}
    </li>)}</ul> : null}
    {links.length ? <ul className="flex flex-wrap gap-3 text-sm">{links.map(link => <li key={link.href}>
      <a href={link.href} target="_blank" rel={plainLinks ? "noopener noreferrer" : "noopener noreferrer nofollow ugc"} className="font-semibold text-accent-ink underline-offset-2 hover:underline">{link.label}{plainLinks ? null : " ↗"}</a></li>)}</ul> : null}
    {project.gallery?.length ? <ul aria-label={t`Gallery`} className="grid grid-cols-2 gap-2 sm:grid-cols-3">{project.gallery.map(image => <li key={image.image_url} className="grid gap-1">
      <img src={image.image_url} alt={image.caption} loading="lazy" decoding="async" className="aspect-square w-full rounded-lg bg-hover object-cover" />
      {image.caption ? <span className="break-words text-xs text-muted">{image.caption}</span> : null}</li>)}</ul> : null}
    {people.length ? <p className="text-sm text-muted">{t`Built by`}{" "}{people.map((person, index) => <span key={`${person.handle ?? person.display_name}-${index}`}>
      {index ? ", " : ""}<Person person={person} /></span>)}</p> : null}
    {actions}
  </article>;
}
