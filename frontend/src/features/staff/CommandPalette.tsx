import { ph, t } from "@lingui/core/macro";
import { consoleSessionHref } from "../../lib/api/sessionContext";
import { useCallback, useEffect, useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTransitionNavigate } from "../../lib/motion";

import { Modal } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { useDebouncedValue } from "../../lib/useDebouncedValue";
import { TAB_LABELS } from "./staffAccess";
import { staffTabPath } from "./staffTabs";
import { SIDEBAR_LABELS } from "./sidebarSections";
import { quickCreateCommands } from "./quickCreate";
import { reportCommands } from "./reportCommands";
import { SearchField } from "../../components/ui/SearchField";
import { searchHub, settingsSearchEntries, type HubEntry } from "./settingsHubCatalog";
import type { SettingsSpace } from "./settingsCatalogAccess";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Hit = { entity: string; id: number; label: string; tab: string; query: Record<string, string> };
type Command = { key: string; label: string; tab: string; query?: Record<string, string>; subPath?: string; hash?: string; detail?: string };
/** Decision 1093: at most this many settings results, so pages and records stay in view. */
const SETTINGS_LIMIT = 8;
/** A settings-catalog result as a palette command: a Settings section (and field), a console view, or a platform page. */
const settingCommand = (entry: HubEntry): Command => {
  const label = t`Settings: ${ph({ title: entry.title })}`;
  if ("section" in entry.target) return { key: `setting-${entry.id}`, label, detail: entry.description, tab: "settings",
    subPath: entry.target.section, hash: entry.target.anchor };
  return { key: `setting-${entry.id}`, label, detail: entry.description, tab: entry.target.tab, subPath: entry.target.view, query: entry.target.query };
};
// Decision 242 (U6): the server adds machine jobs, shop orders, payments, incidents and guest passes, each only
// for a role holding that area's action. A hit opens its area's page, so it is named by what it is.
const ENTITY_LABELS = (): Record<string, string> => ({ jobs: t`Machine job`, shop: t`Shop order`, payments: t`Payment`,
  incidents: t`Incident`, passes: t`Guest pass`,
  organizations: t`Organization`, work_orders: t`Work order`, volunteers: t`Volunteer hours`, to_buy: t`To buy`, donations: t`Donation`,
  lost_found: t`Lost and found`, quizzes: t`Test` });
const hitCommand = (hit: Hit): Command => {
  const link = { tab: hit.tab, filters: hit.query ?? {} };
  const kind = ENTITY_LABELS()[hit.entity] ?? TAB_LABELS[link.tab] ?? hit.entity;
  return { key: `${hit.entity}-${hit.id}`, label: hit.label.startsWith(kind) ? hit.label : `${kind}: ${hit.label}`, tab: link.tab, query: link.filters };
};

export function CommandPalette({ makerspaceId, makerspaceSlug, allowedTabs, guestOnly, singleTenantLocked, ownerName, actions = [], isSuperadmin = false, space, platformHosting, recordSearch = true, open: controlledOpen, onOpenChange }: {
  makerspaceId: number; makerspaceSlug: string; allowedTabs: readonly string[]; guestOnly: boolean; singleTenantLocked: boolean; ownerName: string;
  actions?: readonly string[]; isSuperadmin?: boolean; open?: boolean; onOpenChange?: (open: boolean) => void;
  /** The active space's module and feature switches, for the settings results' gates. */
  space?: SettingsSpace; platformHosting?: boolean;
  /** False on the superadmin's platform pages before a space is chosen: records belong to a space. */
  recordSearch?: boolean;
}) {
  const navigate = useTransitionNavigate();
  const id = useId();
  const [localOpen, setLocalOpen] = useState(false);
  const open = controlledOpen ?? localOpen;
  const setOpen = useCallback((next: boolean) => { setLocalOpen(next); onOpenChange?.(next); }, [onOpenChange]);
  const [search, setSearch] = useState("");
  const [active, setActive] = useState(0);
  const term = useDebouncedValue(search, 250).trim();
  const results = useQuery({
    queryKey: ["staff-search", ownerName, makerspaceId, term],
    queryFn: ({ signal }) => staffRequest<{ results: Hit[] }>(`/admin/search?makerspace_id=${makerspaceId}&q=${encodeURIComponent(term)}`, { signal }),
    enabled: open && recordSearch && term.length >= 2,
    staleTime: 0,
  });
  // Match the old tab name and the sidebar's name ("Inbox", "Home", "Pickups") so either finds the page.
  const needle = search.toLowerCase().trim();
  const commands: Command[] = allowedTabs.filter((tab) => [TAB_LABELS[tab] ?? tab, SIDEBAR_LABELS[tab], tab === "handover" ? "handover" : undefined].some(name => name?.toLowerCase().includes(needle)))
    .map((tab) => ({ key: `tab-${tab}`, label: t`Go to ${ph({ tabLabel: TAB_LABELS[tab] ?? tab })}`, tab }));
  commands.push(...quickCreateCommands(actions, allowedTabs, isSuperadmin).filter(command => command.label.toLowerCase().includes(search.toLowerCase().trim())));
  // Reports are listed only once something is typed, so the empty palette stays a short list of pages.
  if (needle) commands.push(...reportCommands(actions, allowedTabs, isSuperadmin, space).filter(command => command.label.toLowerCase().includes(needle)));
  // Decision 1093: settings from the one shared catalog, each only when this actor may open it.
  if (needle) commands.push(...searchHub(settingsSearchEntries({ actions, isSuperadmin, allowedTabs, space, platformHosting }), needle)
    .slice(0, SETTINGS_LIMIT).map(settingCommand));
  if (term === search.trim() && term.length >= 2) results.data?.results.map(hitCommand).filter((command) => allowedTabs.includes(command.tab)).forEach((command) => commands.push(command));
  const current = Math.min(active, Math.max(0, commands.length - 1));
  useEffect(() => {
    if (open) document.getElementById(`${id}-option-${current}`)?.scrollIntoView?.({ block: "nearest" });
  }, [open, id, current, commands.length]);

  const close = () => { setOpen(false); setSearch(""); setActive(0); };
  useEffect(() => {
    const keydown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        // Keep the existing dialog stack intact when evidence/action dialogs own focus.
        if (!open && document.querySelector('[role="dialog"]')) return;
        setOpen(!open); setSearch(""); setActive(0);
      }
    };
    document.addEventListener("keydown", keydown);
    return () => document.removeEventListener("keydown", keydown);
  }, [open, setOpen]);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- setOpen is deliberately omitted: the palette must close only when the space or owner changes, not when the parent passes a new onOpenChange
  useEffect(() => { setOpen(false); setSearch(""); setActive(0); }, [makerspaceId, ownerName]);

  const run = (command?: Command) => {
    if (!command) return;
    const path = staffTabPath(command.tab, guestOnly, isSuperadmin ? undefined : makerspaceSlug, singleTenantLocked, command.subPath ?? "");
    const query = command.query ? new URLSearchParams(command.query).toString() : "";
    close();
    navigate(consoleSessionHref(path + (query ? `?${query}` : "") + (command.hash ? `#${command.hash}` : "")));
  };
  return <>
    {controlledOpen === undefined ? <button type="button" className="desk-button-ghost ml-5" onClick={() => setOpen(true)} aria-haspopup="dialog">{t`Search and commands `}<kbd>{t`Ctrl/⌘ K`}</kbd></button> : null}
    {open ? <Modal open onClose={close} title={t`Search and commands`}>
      <label htmlFor={`${id}-input`} className="sr-only">{t`Search staff console`}</label>
      <SearchField clearOnEscape={false} id={`${id}-input`} className="desk-input w-full" role="combobox" aria-autocomplete="list" aria-expanded="true" aria-controls={`${id}-list`} aria-activedescendant={commands.length ? `${id}-option-${current}` : undefined}
        value={search} maxLength={100} onChange={(event) => { setSearch(event.target.value); setActive(0); }}
        onKeyDown={(event) => {
          if (["ArrowDown", "ArrowUp", "Home", "End", "Enter"].includes(event.key)) event.preventDefault();
          if (event.key === "ArrowDown") setActive(commands.length ? (current + 1) % commands.length : 0);
          if (event.key === "ArrowUp") setActive(commands.length ? (current + commands.length - 1) % commands.length : 0);
          if (event.key === "Home") setActive(0);
          if (event.key === "End") setActive(Math.max(0, commands.length - 1));
          if (event.key === "Enter") run(commands[current]);
        }} />
      <LiveStatus as="div" aria-live="polite" className="my-2 text-xs text-muted">{results.isFetching ? t`Searching…` : t`${ph({ commandsCount: commands.length })} commands and results`}</LiveStatus>
      {results.error && term.length >= 2 ? <p role="alert" className="text-sm text-danger">{t`Search unavailable: ${ph({ errorMessage: results.error.message })}`}</p> : null}
      <ul id={`${id}-list`} role="listbox" aria-label={t`Commands and results`} className="max-h-80 overflow-y-auto">
        {commands.map((command, index) => <li key={command.key} id={`${id}-option-${index}`} role="option" aria-selected={index === current}
          className={`min-w-0 cursor-pointer break-words rounded p-3 ${index === current ? "bg-surface font-semibold" : ""}`}
          onMouseDown={(event) => event.preventDefault()} onClick={() => run(command)}>{command.label}
          {command.detail ? <span className="block text-sm font-normal text-muted">{command.detail}</span> : null}</li>)}
      </ul>
      {!commands.length && !results.isFetching ? <p className="text-sm text-muted">{t`No matching commands or results.`}</p> : null}
    </Modal> : null}
  </>;
}
