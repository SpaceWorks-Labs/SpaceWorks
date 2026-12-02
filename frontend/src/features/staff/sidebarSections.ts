import { t } from "@lingui/core/macro";
import {
  Home, Inbox, ClipboardList, Hand, PackageCheck, Wallet, Boxes, Wrench, ClipboardCheck,
  ArrowLeftRight, ShoppingCart, Tags, Container, BookOpen, ShieldCheck, QrCode, ScanLine,
  Upload, Cog, Monitor, Users, Calendar, CalendarClock, CreditCard, ChartNoAxesCombined,
  ScrollText, CircleAlert, Building2, Network, Settings, Mail, KeyRound, Download,
  DatabaseBackup, Gauge, Puzzle, MoveRight, Globe, LayoutGrid, CalendarCheck, Undo2, Lock, Landmark, type LucideIcon,
  PackageMinus, HardHat, UserCog, ShieldAlert, HardDrive,
  Store, TriangleAlert, CalendarDays, HandHeart, SlidersHorizontal, ListTodo,
} from "lucide-react";
import type { ShellItem, ShellSection } from "../../components/shell";
import { TAB_LABELS } from "./staffAccess";
import { staffTabPath } from "./staffTabs";

type Definition = { key: string; label?: string; caption?: string; tabs: string[]; more?: string[] };
// SA-4 (decision 285): the superadmin headings use the /control/ group names (platformSettingsGroups.ts).
// Inventory, Machines, Events, Bookings, Shop and Money have no platform-wide page, so they never appear here.
const PLATFORM_SECTIONS: readonly Definition[] = [
  // UX-FIX-2: nine one-item headings over nine links became one "Platform" heading, so no heading repeats
  // its own link. The order still follows the /control/ groups.
  { key: "platform", label: t`Platform`, tabs: ["platform-dashboard", "platform-spaces", "platform-access", "platform-inbox", "platform-analytics",
    "platform-limits", "platform-data", "platform-security", "platform"] },
];
export const SIDEBAR_SECTIONS: readonly Definition[] = [
  // The superadmin's platform pages come first: before a space is chosen they are the whole menu.
  // Decision 285: their order follows the /control/ groups (Overview, Spaces, People & roles, Messaging &
  // notifications, Integrations & analytics, Limits & hosting, Data & recovery, Security & audit), then settings.
  ...PLATFORM_SECTIONS,
  // "My channels" is a personal setting: it lives in the account menu (StaffShell), not here (1.0.0 row 10).
  // UX-FIX-2: one "Today" group for every role (the Space Manager's name): the day's queues and the counter.
  // Role-screen audit 1.0.0: the counter's queues only, never money pages.
  { key: "today", label: t`Today`, tabs: ["dashboard", "decisions", "schedule", "notifications", "requests", "direct", "handover", "incidents"] },
  { key: "shop", label: t`Shop`, tabs: ["shop"] },
  { key: "inventory", label: t`Inventory`, tabs: ["inventory", "ledger", "scanner", "needsfix", "stocktake", "transfers", "tobuy", "consumables"], more: ["categories", "containers", "warranty", "qr", "bulk"] },
  { key: "machines", label: t`Machines`, tabs: ["machines", "devices", "repairs"] },
  // The same Events / Bookings / People / Money headings the Space Manager's menu uses.
  { key: "events", label: t`Events`, tabs: ["events", "granted"] },
  { key: "bookings", label: t`Bookings`, tabs: ["bookings"] },
  { key: "people", label: t`People`, tabs: ["users", "members", "cards"] },
  { key: "money", label: t`Money`, tabs: ["payments", "refunds", "finance", "donations"] },
  { key: "insights", label: t`Insights`, tabs: ["reports", "analytics", "audit", "accountability"] },
  { key: "organizations", label: t`Organizations`, caption: t`Across venues`, tabs: ["organizations", "organized", "organization-analytics"] },
  { key: "settings", tabs: ["settings", "security", "emailtemplates", "email-logs", "api", "exports", "backups", "usage", "modules", "migration"] },
];
export const SIDEBAR_LABELS: Readonly<Record<string, string>> = {
  // UX-FIX-2: every other nav name comes from TAB_LABELS (the single source). Only these two are shell-short
  // names kept on purpose: "Home" for the landing page and "Items" under the Inventory heading.
  dashboard: t`Home`, inventory: t`Items`,
};
const ICONS: Record<string, LucideIcon> = {
  dashboard: Home, decisions: ListTodo, notifications: Inbox, channels: Settings, requests: ClipboardList, direct: Hand, handover: PackageCheck,
  payments: Wallet, refunds: Undo2, finance: Landmark, inventory: Boxes, needsfix: Wrench, stocktake: ClipboardCheck, transfers: ArrowLeftRight,
  tobuy: ShoppingCart, categories: Tags, containers: Container, ledger: BookOpen, warranty: ShieldCheck,
  qr: QrCode, scanner: ScanLine, bulk: Upload, machines: Cog, devices: Monitor, members: Users,
  events: Calendar, bookings: CalendarClock, cards: CreditCard, reports: ChartNoAxesCombined,
  audit: ScrollText, accountability: CircleAlert, organizations: Building2, organized: Calendar, granted: CalendarCheck,
  "organization-analytics": Network, settings: Settings, security: Lock, users: Users, emailtemplates: Mail,
  "email-logs": Mail, api: KeyRound, exports: Download, backups: DatabaseBackup, usage: Gauge,
  modules: Puzzle, migration: MoveRight, "platform-dashboard": Globe, "platform-spaces": LayoutGrid, "platform-inbox": Inbox, platform: Settings,
  "platform-access": UserCog, "platform-security": ShieldAlert, "platform-data": HardDrive, "platform-limits": SlidersHorizontal,
  consumables: PackageMinus, repairs: HardHat, analytics: ChartNoAxesCombined, "platform-analytics": ChartNoAxesCombined,
  shop: Store, incidents: TriangleAlert, schedule: CalendarDays,
  // The donations screens shipped without a sidebar icon, which crashed every full-access menu.
  donations: HandHeart,
};

/**
 * The Space Manager holds every action, so the generic grouping above handed them nine
 * long sections. Their menu is grouped by TASK instead (owner, 2026-10-16): what needs
 * doing today, people, each domain, money, then settings behind one collapsed family.
 * Less-used destinations sit under each group's "More". Nothing is dropped: every tab of
 * SIDEBAR_SECTIONS appears here as well (sidebarSections.test walks the old list).
 */
export const SPACE_MANAGER_SECTIONS: readonly Definition[] = [
  { key: "today", label: t`Today`, tabs: ["dashboard", "decisions", "schedule", "notifications", "requests", "direct", "handover", "incidents"] },
  { key: "people", label: t`People`, tabs: ["users", "members", "cards"] },
  { key: "inventory", label: t`Inventory`, tabs: ["inventory", "needsfix", "tobuy", "consumables", "scanner"],
    more: ["ledger", "stocktake", "transfers", "categories", "containers", "warranty", "qr", "bulk"] },
  { key: "machines", label: t`Machines`, tabs: ["machines", "devices", "repairs"] },
  { key: "events", label: t`Events`, tabs: ["events", "granted"] },
  { key: "bookings", label: t`Bookings`, tabs: ["bookings"] },
  { key: "shop", label: t`Shop`, tabs: ["shop"] },
  { key: "money", label: t`Money`, tabs: ["payments", "refunds", "finance", "donations"] },
  // Role-screen audit 1.0.0: reports cover every area and the audit log is not a setting,
  // so both sit under Insights, the heading every other role already sees them under.
  { key: "insights", label: t`Insights`, tabs: ["reports", "analytics", "audit", "accountability"] },
  { key: "organizations", label: t`Organizations`, caption: t`Across venues`, tabs: ["organizations", "organized", "organization-analytics"] },
  { key: "settings", tabs: ["settings", "security", "emailtemplates", "email-logs", "api", "exports", "backups", "usage", "modules", "migration"] },
  ...PLATFORM_SECTIONS,
];
const SPACE_MANAGER_LABELS: Readonly<Record<string, string>> = {};

// Role-screen audit 1.0.0: Repairs, To buy, Consumables and Warranties serve several areas
// and the server narrows their rows to the actor's area. In the generic menu each one sits
// with the first area the actor actually runs (the section holding that anchor tab), so a
// Booking Manager finds room repairs under Bookings, an Inventory Manager item repairs under
// Inventory, and nobody gets an "Inventory" or "Machines" heading for an area they do not
// manage. A Technician, who runs none of the anchors, gets a Maintenance heading.
// UI-TENANCY P2-8 (one fixed home per shared tab) was NOT applied: it would give a Booking Manager a
// "Machines" heading over room repairs, which this owner-approved audit rules out. For a role that runs
// every anchor (the Space Manager) both rules give the same homes. Owner call (UI-VERIFY.md).
const SHARED_HOMES: Readonly<Record<string, readonly string[]>> = {
  repairs: ["machines", "inventory", "bookings"], tobuy: ["inventory", "machines"],
  consumables: ["inventory", "machines"], warranty: ["inventory", "machines"],
};
const ANCHOR_TAB: Readonly<Record<string, string>> = { inventory: "inventory", machines: "machines", bookings: "bookings" };

function placeSharedTabs(allowed: readonly string[]): Definition[] {
  const shared = Object.keys(SHARED_HOMES);
  const sections: Definition[] = SIDEBAR_SECTIONS.map(section => ({ ...section,
    tabs: section.tabs.filter(tab => !shared.includes(tab)), more: section.more?.filter(tab => !shared.includes(tab)) }));
  const maintenance: Definition = { key: "maintenance", label: t`Maintenance`, tabs: [] };
  sections.splice(sections.findIndex(section => section.key === "insights"), 0, maintenance);
  for (const tab of shared) {
    const home = SHARED_HOMES[tab].find(key => allowed.includes(ANCHOR_TAB[key])) ?? "maintenance";
    const target = sections.find(section => section.key === home)!;
    if (tab === "warranty" && home === "inventory") target.more = [...target.more ?? [], tab];
    else target.tabs = [...target.tabs, tab];
  }
  return sections;
}

/** Presentation only: the caller supplies the already permission/module-filtered tab set.
 *  `spaceManager` selects the task-grouped menu; every other role keeps SIDEBAR_SECTIONS.
 *  `membershipOn` (the space runs the `membership` module) names the People heading "People &
 *  membership", the MODULES.md area name, so plans, renewals and cards are findable (UI audit P3-2). */
export function sidebarSections(moduleAllowedTabs: readonly string[], activeKey: string,
  path: (tab: string) => string = tab => staffTabPath(tab, false), onSelect?: (tab: string) => void,
  flat = false, spaceManager = false, membershipOn = false): ShellSection[] {
  const labels: Readonly<Record<string, string>> = spaceManager ? { ...SIDEBAR_LABELS, ...SPACE_MANAGER_LABELS } : SIDEBAR_LABELS;
  const item = (key: string): ShellItem => ({ key, label: labels[key] ?? TAB_LABELS[key], href: path(key), icon: ICONS[key], onSelect: () => onSelect?.(key) });
  if (flat) return [{ key: "desk", items: ["dashboard", "decisions", "requests", "direct", "handover", "payments", "notifications", "ledger", "granted"].filter(key => moduleAllowedTabs.includes(key)).map(item) }];
  return (spaceManager ? SPACE_MANAGER_SECTIONS : placeSharedTabs(moduleAllowedTabs)).map(section => {
    const items = section.tabs.filter(key => moduleAllowedTabs.includes(key)).map(item);
    const more = section.more?.filter(key => moduleAllowedTabs.includes(key)).map(item);
    // An area manager's "settings" pages are only Email templates and the API-access
    // request: a collapsed "Settings" button that opens one of those reads as space
    // settings they do not have, so without Settings or Security the pages sit flat.
    if (section.key === "settings" && items.some(child => child.key === "settings" || child.key === "security")) {
      const familyOpen = items.some(child => child.key === activeKey);
      // Staff & roles now sits under People for every role, so the family holds settings only.
      return { key: section.key, label: undefined, items: [{
        key: "settings-family", label: t`Settings`, href: items[0].href, icon: Settings,
        onSelect: items[0].onSelect, children: familyOpen ? items : undefined,
      }] };
    }
    const label = section.key === "settings" ? t`Tools`
      : section.key === "people" && membershipOn ? t`People & membership` : section.label;
    return { key: section.key, label, caption: section.caption, items, more };
  }).filter(section => section.items.length || section.more?.length);
}
