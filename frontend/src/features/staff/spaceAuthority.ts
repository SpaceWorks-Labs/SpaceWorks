import { t } from "@lingui/core/macro";
import type { StaffAuthUser } from "../../lib/api";

type SpaceEntry = StaffAuthUser["makerspaces"][number];

/**
 * Tabs whose endpoints find the space through `rbac.scope_by_makerspace`, which is
 * membership-only by design (INVARIANTS, "Org grants confer ACTIONS, never IDENTITY";
 * pinned by tests/organizations/test_org_remaining_surfaces.py). A person whose access to a
 * space comes only from an organization grant gets 404 there, so the console hides them
 * instead of landing that person on an error panel (UI-TENANCY P1-1). `decisions` is the
 * Requests hub (operations/views_requests_hub.py), which resolves the space the same way.
 */
export const MEMBERSHIP_ONLY_TABS: readonly string[] = ["dashboard", "decisions", "schedule", "consumables"];

/** The `/auth/me` entry reaches this space only through an organization (no local membership row). */
export function isOrganizationDerived(entry?: Pick<SpaceEntry, "source"> | null) {
  return entry?.source === "organization";
}

/** Drops the membership-only tabs for an organization-derived entry; anything else is unchanged. */
export function tabsForSpaceAuthority(tabs: readonly string[], entry?: Pick<SpaceEntry, "source"> | null): readonly string[] {
  return isOrganizationDerived(entry) ? tabs.filter(tab => !MEMBERSHIP_ONLY_TABS.includes(tab)) : tabs;
}

/** With no dashboard, an organization-derived staffer lands on their first work page, not the personal inbox. */
export function workLandingTab(tabs: readonly string[]): string | undefined {
  return tabs.find(tab => !["usage", "notifications", "channels", "granted"].includes(tab));
}

/**
 * What the person is in this space. For an organization-derived entry `role_name` holds the
 * organization's name (auth payload contract), so it is said as organization access rather
 * than shown as if it were a role (UI-TENANCY P2-1).
 */
export function spaceRoleLabel(entry?: Pick<SpaceEntry, "source" | "role_name" | "role_names"> | null): string | undefined {
  if (!entry) return undefined;
  if (isOrganizationDerived(entry)) {
    const organization = entry.role_name;
    return organization ? t`${organization} (organization access)` : t`Organization access`;
  }
  return entry.role_names?.length ? entry.role_names.join(" + ") : entry.role_name || undefined;
}

/** One workspace-switcher entry: the space, what the person is there, and which one is open. */
export function switcherLabel(name: string, role: string | undefined, current: boolean) {
  const base = role ? `${name} · ${role}` : name;
  return current ? t`${base} (current)` : base;
}

/** UI-TENANCY P3-2: the URL parameter that names the superadmin's chosen space (the platform URL has no slug). */
export const SPACE_HINT = "for_space";
/** Tabs that are not about one space: their links never carry the space. */
const SPACELESS_TABS = ["organizations", "granted", "organized", "organization-analytics"];

/** Whether a superadmin link to this tab carries the chosen space. */
export function tabCarriesSpace(tab: string, globalTabs: readonly string[]) {
  return !!tab && !globalTabs.includes(tab) && !SPACELESS_TABS.includes(tab);
}

/** Adds `for_space=<slug>` to a console href unless it already names a space (`for_space` or the older `space`). */
export function withSpaceHint(href: string, slug: string) {
  const url = new URL(href, "http://console.invalid");
  if (!url.searchParams.has(SPACE_HINT) && !url.searchParams.has("space")) url.searchParams.set(SPACE_HINT, slug);
  return url.pathname + url.search + url.hash;
}
