import { currentSessionContext } from "../../lib/api/sessionContext";
import { capabilityOn, featureEnabled } from "../../lib/features";
import type { Makerspace } from "./panels/shared";
import { readStorage, removeStorage, writeStorage } from "../../lib/safeStorage";

// The single map from a staff tab to the module key(s) its backend surface is guarded by.
// `getStaffAccess` decides permissions and nothing else -- a tab named in both places is
// how one ends up gated in the sidebar but not on the route.
//
// A tab is listed only when a module can genuinely remove it. Five are deliberately
// absent, each for a reason that looks like an oversight:
//   * `organized` / `organization-analytics` -- organization grants are cross-venue, so
//                     the currently selected makerspace's switches say nothing about them.
//   * `members`    -- the panel mixes the never-gated staff roster and role assignment
//                     with the membership-gated community queue. Gating the tab would let
//                     a space lock itself out of its own administration (plan A7), so the
//                     module is applied to the sections inside it instead.
//   * `email-logs` -- a message blocked by the `email` module is recorded as a terminal
//                     SKIPPED row precisely so the operator can see what the toggle
//                     suppressed. Gating the log would hide the evidence it exists to show.
//   * `emailtemplates` -- gated per stream by the server; the hardware and printing
//                     streams are always present, so the tab always has content.
const LOAN_TABS = new Set(["requests", "inventory", "categories", "needsfix", "ledger", "accountability", "warranty", "direct", "containers", "transfers", "stocktake", "bulk", "qr", "scanner"]);

export const TAB_MODULES: Record<string, string[]> = {
  direct: ["public_inventory"],
  notifications: ["notifications"],
  machines: ["machines"],
  devices: ["devices"],
  handover: ["machine_service"],
  events: ["events"],
  bookings: ["bookings"],
  // A card belongs to a membership; without that module every member-card endpoint 404s.
  cards: ["membership"],
  transfers: ["stock_transfers"],
  stocktake: ["stocktake"],
  containers: ["containers"],
  bulk: ["bulk_import"],
  // Not the core `qr_management`, which no operator can switch off and which therefore
  // gated nothing. Every action in QrTools is batch-scoped -- `canAddItemQr`,
  // `canReprintAsset` and `canGenerateAssets` all require a selected batch -- so without
  // this module the tab is a form whose every submission 404s. Core QR issuance is still
  // reachable from the scanner and inventory panels.
  qr: ["qr_print_batches"],
  scanner: ["scanner"],
  reports: ["reports"],
  // M1: the backend (operations/accountability_access.py) refuses the page with 404 unless `reports` is on.
  accountability: ["reports"],
  // L22: the per-space shop is its own module, off by default.
  shop: ["shop"],
  analytics: ["analytics"],
};

// Tabs switched by per-parent capabilities rather than a module key (#97, #128 C-9): one
// To-Buy list and one warranty app serve two parents, so either parent's switch shows it.
export const TAB_FEATURES: Record<string, string[]> = {
  tobuy: ["inventory.tobuy", "machines.tobuy"],
  warranty: ["inventory.warranty", "machines.warranty"],
  // Lane L5: the finance tab holds the ledger and the money queues, each with its own switch.
  finance: ["finance.ledger", "billing.offline_claims", "billing.maker_checker", "billing.capture_flags",
    "billing.disputes", "billing.collection_sheet"], donations: ["finance.donations", "finance.sponsors"], // decision 242(m)
  // Lane L12 (MI-40): the merged consumables list.
  consumables: ["inventory.consumables"],
  // Lane L16: repairs, issue reporting and item/room maintenance, under each parent.
  repairs: ["machines.repairs", "machines.issue_reporting", "inventory.repairs", "inventory.issue_reporting",
    "bookings.room_repairs", "bookings.issue_reporting", "inventory.maintenance", "bookings.room_maintenance"],
  // Decision 223 (k): the incident register is a standalone capability (no parent module).
  incidents: ["safety.incidents"],
};

// Role-screen audit 1.0.0: a shared tab needs a switch in an area the ACTOR works in (the
// server narrows rows to those areas, so a Booking Manager would otherwise open an always-empty
// Repairs page). Actors with none of these actions (Space Manager, Technician) keep any-switch.
const AREA_SWITCHES: Record<string, Record<string, string[]>> = {
  repairs: { manage_machines: ["machines.repairs", "machines.issue_reporting"],
    edit_inventory: ["inventory.repairs", "inventory.issue_reporting", "inventory.maintenance"],
    manage_bookings: ["bookings.room_repairs", "bookings.issue_reporting", "bookings.room_maintenance"] },
  tobuy: { edit_inventory: ["inventory.tobuy"], manage_machines: ["machines.tobuy"], manage_printing: ["machines.tobuy"] },
  warranty: { edit_inventory: ["inventory.warranty"], manage_machines: ["machines.warranty"], manage_printing: ["machines.warranty"] },
};

function actorSwitches(tabName: string, actions?: readonly string[]) {
  const byAction = AREA_SWITCHES[tabName];
  if (!byAction || !actions || actions.includes("manage_makerspace")) return undefined;
  const keys = Object.entries(byAction).filter(([action]) => actions.includes(action)).flatMap(([, keys]) => keys);
  return keys.length ? keys : undefined;
}

// Tabs whose backing app can be tombstoned out of a deployment but which no module
// key describes. `warranty` is gated by core `staff_admin`, so dropping a module key
// cannot hide it -- without this the tab would survive the tombstone and 404 on every
// request. Tabs that do have their own key need no entry: the server already omits a
// tombstoned app's key from `enabled_modules`.
const TAB_APPS: Record<string, string> = {
  organized: "events",
  warranty: "warranty",
  migration: "tenant_migration",
};

const TAB_PATHS: Record<string, string> = {
  direct: "direct-handout",
  needsfix: "to-be-fixed",
  tobuy: "to-buy",
  bulk: "bulk-import",
  qr: "qr-tools",
  api: "api-access",
  emailtemplates: "email-templates",
  "email-logs": "email-log",
  modules: "modules",
  exports: "data-export",
  backups: "backup-restore",
  migration: "tenant-migration",
  cards: "member-cards",
  organized: "organized-events",
  granted: "assigned-events",
  "organization-analytics": "organization-analytics",
};

const PATH_TABS = Object.fromEntries(
  Object.entries(TAB_PATHS).map(([tab, path]) => [path, tab]),
);

export const STAFF_SELECTED_MAKERSPACE_KEY = "spaceworks.staff.selectedMakerspace";
export const STAFF_ACTIVE_TAB_KEY = "spaceworks.staff.activeTab";

// Only the two capability fields, not the whole Makerspace. A full row satisfies this
// structurally, so every caller is unaffected -- and it stops the signature from claiming
// a dependency on identity fields (slug, domain, chat id) that this never reads.
type TabCapabilities = Pick<
  Makerspace,
  "enabled_modules" | "enabled_features" | "unavailable_apps"
>;

/** `actions` (optional, the actor's effective actions) narrows shared tabs to the actor's areas. */
export function filterTabsByEnabledModules(tabs: readonly string[], makerspace?: TabCapabilities, actions?: readonly string[], isSuperadmin = false) {
  const unavailable = new Set(makerspace?.unavailable_apps ?? []);
  // Checked before the module gate and outside the early return below: an app the
  // deployment does not ship is unreachable no matter what the tenant enabled, and a
  // makerspace row that has not loaded its modules yet must not show it either.
  const shipped = tabs.filter((tabName) => !unavailable.has(TAB_APPS[tabName] ?? "")
    && !(tabName === "granted" && unavailable.has("events") && unavailable.has("bookings")));

  const modules = makerspace?.enabled_modules;
  if (!modules) return shipped;
  const enabled = new Set(modules);
  return shipped.filter((tabName) => {
    if (tabName === "direct" && (isSuperadmin || actions?.includes("return_request"))) return true;
    if (LOAN_TABS.has(tabName) && !(tabName === "warranty" && enabled.has("machines")) && makerspace.enabled_features !== undefined
      && !featureEnabled(makerspace.enabled_features, "loans.enabled")) return false;
    if (tabName === "direct") {
      return featureEnabled(makerspace.enabled_features ?? [], "inventory.self_checkout");
    }
    const switches = actorSwitches(tabName, actions) ?? TAB_FEATURES[tabName];
    if (switches && makerspace.enabled_features !== undefined) {
      return switches.some((key) => capabilityOn(makerspace, key));
    }
    const required = TAB_MODULES[tabName];
    return !required || required.some((moduleName) => enabled.has(moduleName));
  });
}

export function readStoredMakerspace(context = currentSessionContext()) {
  const value = Number(readStorage(`${STAFF_SELECTED_MAKERSPACE_KEY}:${context}`));
  return Number.isFinite(value) && value > 0 ? value : null;
}

export function readStoredStaffTab() {
  return pathToTab(readStorage(`${STAFF_ACTIVE_TAB_KEY}:${currentSessionContext()}`));
}

export function persistSelectedMakerspace(value: number | null, context = currentSessionContext()) {
  if (value === null) removeStorage(`${STAFF_SELECTED_MAKERSPACE_KEY}:${context}`);
  else writeStorage(`${STAFF_SELECTED_MAKERSPACE_KEY}:${context}`, String(value));
}

export function persistStaffTab(tab: string, context = currentSessionContext()) {
  if (tab) writeStorage(`${STAFF_ACTIVE_TAB_KEY}:${context}`, tab);
  else removeStorage(`${STAFF_ACTIVE_TAB_KEY}:${context}`);
}

export function staffBasePath(guestOnly: boolean) {
  return guestOnly ? "/guest-admin" : "/admin";
}

// Tabs allowed to carry a subpath. Everything else NORMALISES trailing segments away, and
// that behaviour is deliberate: a stale deep link to `/admin/inventory/whatever` should land
// on the inventory tab, not 404. Relaxing it globally would change how every existing
// bookmark resolves, so the exception is opt-in: machine-type pages and the routed
// Settings subpages (`/admin/settings/<section>`, 1.0.0), machine-type views
// (`/admin/machines/<id-slug>/<view>`) and the Shop and Finance views (`/admin/shop/pos`,
// `/admin/finance/disputes`; useRoutedSubTab.ts).
// `platform-limits/<id>` opens one space's limits; `platform/spaces/<id>/limits` (inbox notices) redirects there.
const TABS_WITH_SUBPATHS = new Set(["machines", "settings", "shop", "finance", "donations", "security", "platform-limits", "platform"]);
/** The superadmin's platform pages: they open without a chosen space (no picker, no slug). */
export const SUPERADMIN_GLOBAL_TABS: readonly string[] = ["platform-dashboard", "platform-spaces", "platform-inbox", "platform-access",
  "platform-security", "platform-data", "platform-limits", "platform", "platform-analytics"];
// UI-TENANCY P2-7: the cross-venue organization pages are global too, so /admin/organized-events and
// /admin/organization-analytics open without the picker and keep one URL whichever space is selected.
const GLOBAL_TABS = new Set(["organizations", "organized", "organization-analytics", "granted", ...SUPERADMIN_GLOBAL_TABS]);

export function staffTabPath(
  tab: string,
  guestOnly: boolean,
  makerspaceSlug?: string | null,
  singleTenantLocked = false,
  subPath = "",
) {
  const pagePath = tabToPath(tab);
  const suffix = subPath && TABS_WITH_SUBPATHS.has(tab) ? `/${subPath}` : "";
  if (makerspaceSlug && !singleTenantLocked && !GLOBAL_TABS.has(tab)) {
    return `/m/${makerspaceSlug}/admin/${pagePath}${suffix}`;
  }
  return `${staffBasePath(guestOnly)}/${pagePath}${suffix}`;
}

export function staffPathState(pathname: string, guestOnly: boolean) {
  const scoped = /^\/m\/([^/]+)\/admin(?:\/([^/]+))?(?:\/(.*))?$/.exec(pathname);
  if (scoped) {
    return {
      makerspaceSlug: scoped[1],
      tab: pathToTab(scoped[2] ?? ""),
      subPath: trimSlashes(scoped[3] ?? ""),
    };
  }

  const basePath = staffBasePath(guestOnly);
  if (!pathname.startsWith(basePath)) {
    return { makerspaceSlug: "", tab: "", subPath: "" };
  }
  const relative = pathname.slice(basePath.length).replace(/^\/+/, "");
  const [first, ...rest] = relative.split("/");
  return {
    makerspaceSlug: "",
    tab: pathToTab(first ?? ""),
    subPath: trimSlashes(rest.join("/")),
  };
}

export function staffSubPathFromPath(pathname: string, guestOnly: boolean) {
  return staffPathState(pathname, guestOnly).subPath;
}

/** Which subpath survives `StaffWorkspace`'s canonicalization of the URL.
 *
 * Extracted so the rule is testable. `StaffWorkspace` rewrites the location to the
 * canonical path for the active tab, and while that path was built without the subpath a
 * per-type deep link could never survive its first render: `/admin/machines/12-laser` and
 * `/admin/machines` differ, so the redirect fired on every load and stripped the segment.
 *
 * The subpath is kept ONLY when the route already resolved to the tab being rendered.
 * Otherwise the requested tab was denied, unavailable or absent, the actor is being sent
 * somewhere else, and carrying a machine-type segment onto a different tab would be
 * meaningless at best.
 */
export function keptStaffSubPath(routeTab: string, activeTab: string, routeSubPath: string) {
  return routeTab && routeTab === activeTab ? routeSubPath : "";
}

function trimSlashes(value: string) {
  return value.replace(/^\/+|\/+$/g, "");
}

// Machine-type subpage segments live in their own module; re-exported so existing imports keep resolving.
export { machineTypeSegment, parseMachineTypeSegment } from "./staffTabMachineTypes";

export function staffMakerspaceSlugFromPath(pathname: string, guestOnly: boolean) {
  return staffPathState(pathname, guestOnly).makerspaceSlug;
}

export function tabFromStaffPath(pathname: string, guestOnly: boolean) {
  return staffPathState(pathname, guestOnly).tab;
}

export function tabToPath(tab: string) {
  return TAB_PATHS[tab] ?? tab;
}

function pathToTab(path: string | null) {
  if (path === "printing") return "machines";
  // Staff alerts about a machine-service request link to /admin/machine-service/requests/<id>; the Machines tab owns those jobs.
  if (path === "machine-service") return "machines";
  if (!path) {
    return "";
  }
  return PATH_TABS[path] ?? path;
}
