import { QueryErrors } from "../../components/ui/QueryErrors";
import { ph, plural, t } from "@lingui/core/macro";
import { useContext, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Circle, Users } from "lucide-react";

import { ProgressBar } from "../../components/ui";
import { useChannels } from "../notifications/channelsApi";
import type { Makerspace } from "./panels/shared";
import { hubEntries, searchHub, setupChecklist, type HubEntry, type HubTarget } from "./settingsHubCatalog";
import { SettingsAuthorityCard } from "./SettingsAuthorityCard";
import { SearchField } from "../../components/ui/SearchField";
import { StaffListContext } from "./StaffListContext";
import { focusSettingTarget, withQuery } from "./settingsDeepLink";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Props = { makerspace: Makerspace; sectionIds: readonly string[]; allowedTabs: readonly string[];
  tabHref: (tab: string, view?: string) => string;
  /** Sections on their own routed subpages: link to them instead of scrolling this page. */
  sectionHref?: (section: string) => string };

const linkClass = "flex min-h-11 min-w-0 items-center gap-3 rounded-lg px-3 py-2 text-sm hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

function jump(section: string) {
  const target = document.getElementById(section);
  target?.scrollIntoView?.({ block: "start" });
  target?.focus({ preventScroll: true });
}

function Destination({ target, tabHref, sectionHref, children }: { target: HubTarget; tabHref: Props["tabHref"]; sectionHref?: Props["sectionHref"]; children: ReactNode }) {
  if ("tab" in target) return <Link className={linkClass} to={withQuery(tabHref(target.tab, target.view), target.query)}>{children}</Link>;
  // Decision 1093: a field result carries its id as the hash; the settings nav focuses it on arrival.
  const hash = target.anchor ? `#${target.anchor}` : "";
  if (sectionHref) return <Link className={linkClass} to={`${sectionHref(target.section)}${hash}`}>{children}</Link>;
  return <a className={linkClass} href={`#${target.anchor ?? target.section}`} onClick={event => { event.preventDefault();
    if (!target.anchor || !focusSettingTarget(target.anchor)) jump(target.section); }}>{children}</a>;
}

/**
 * The top of the Settings page: one search over every setting (on this page and on the
 * settings pages beside it), the setup checklist, and Staff & roles, which a Space Manager
 * needs more often than any switch.
 */
export function SettingsHub({ makerspace, sectionIds, allowedTabs, tabHref, sectionHref }: Props) {
  const [query, setQuery] = useState("");
  const notifications = sectionIds.includes("channels");
  const channels = useChannels(makerspace.id, notifications);
  // Decision 1093: with the console's actions known, each entry must also pass its own rbac and module gate.
  const staff = useContext(StaffListContext);
  const entries = hubEntries(sectionIds, allowedTabs, staff.actions ? { actions: staff.actions, isSuperadmin: Boolean(staff.isSuperadmin),
    // This page is the Settings tab, so the actor holds it even if the caller's list omits it.
    allowedTabs: [...allowedTabs, "settings"], space: makerspace, hostingAvailable: sectionIds.includes("hosting") } : undefined);
  const results = searchHub(entries, query);
  const checklist = setupChecklist(makerspace, { channelsReady: notifications && channels.data
    ? channels.data.results.some(row => row.enabled) : undefined });
  const done = checklist.filter(item => item.done).length;
  const pages = entries.filter(entry => "tab" in entry.target && entry.target.tab !== "users");
  return <><QueryErrors queries={[channels]} />{<div className="grid min-w-0 gap-5 py-4">
    {allowedTabs.includes("users") ? <Link to={tabHref("users")}
      className="flex min-h-11 min-w-0 items-center gap-3 rounded-xl border border-line bg-surface p-4 hover:bg-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus">
      <Users aria-hidden="true" size={24} className="shrink-0 text-accent-ink" />
      <span className="grid min-w-0 flex-1 gap-0.5"><span className="font-semibold text-ink">{t`Staff & roles`}</span>
        <span className="text-sm text-muted">{t`Give staff roles to people in this space, invite them by email and choose the machine types they manage.`}</span></span>
      <span aria-hidden="true" className="text-muted">→</span>
    </Link> : null}
    {allowedTabs.includes("users") ? <SettingsAuthorityCard makerspaceId={makerspace.id} /> : null}
    <div role="search" className="grid min-w-0 gap-2">
      <label className="text-sm font-semibold text-ink" htmlFor="settings-hub-search">{t`Search settings`}</label>
      <SearchField id="settings-hub-search" className="desk-input w-full" value={query} placeholder={t`Try “WhatsApp”, “loan days” or “logo”`}
        onChange={event => setQuery(event.target.value)} />
    </div>
    {query.trim() ? <section aria-label={t`Search results`} className="grid min-w-0 gap-1">
      <LiveStatus className="text-sm text-muted">{results.length ? plural(ph({ count: results.length }), { one: "# matching setting", other: "# matching settings" }) : t`No settings match. Try another word.`}</LiveStatus>
      <ul className="grid min-w-0 gap-1">{results.map((entry: HubEntry) => <li key={entry.id}>
        <Destination target={entry.target} tabHref={tabHref} sectionHref={sectionHref}><span className="grid min-w-0 gap-0.5">
          <span className="font-semibold text-ink">{entry.title}</span><span className="text-muted">{entry.description}</span></span></Destination>
      </li>)}</ul>
    </section> : <>
      <section aria-label={t`Setup checklist`} className="grid min-w-0 gap-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2"><h3 className="title-section">{t`Setup checklist`}</h3>
          <span className="text-sm text-muted tabular-nums">{t`${done} of ${ph({ checklistCount: checklist.length })} done`}</span></div>
        <ProgressBar value={checklist.length ? done / checklist.length : 0} label={t`Setup progress`} />
        <ul className="grid min-w-0 gap-1 sm:grid-cols-2">{checklist.map(item => <li key={item.id}>
          <Destination target={item.target} tabHref={tabHref} sectionHref={sectionHref}>
            {item.done ? <CheckCircle2 aria-hidden="true" size={20} className="shrink-0 text-success-ink" /> : <Circle aria-hidden="true" size={20} className="shrink-0 text-muted" />}
            <span className={item.done ? "text-muted" : "font-semibold text-ink"}><span aria-hidden="true">{item.label}</span><span className="sr-only">{item.done ? t`${ph({ stepLabel: item.label })}: done` : t`${ph({ stepLabel: item.label })}: to do`}</span></span>
          </Destination></li>)}</ul>
      </section>
      {pages.length ? <section aria-label={t`More settings pages`} className="grid min-w-0 gap-1">
        <h3 className="title-section">{t`More settings`}</h3>
        <ul className="grid min-w-0 gap-1 sm:grid-cols-2">{pages.map(entry => <li key={entry.id}>
          <Destination target={entry.target} tabHref={tabHref} sectionHref={sectionHref}><span className="grid min-w-0 gap-0.5">
            <span className="font-semibold text-ink">{entry.title}</span><span className="text-muted">{entry.description}</span></span></Destination>
        </li>)}</ul>
      </section> : null}
    </>}
  </div>}</>;
}
