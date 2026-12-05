import { capabilityOn } from "../../lib/features";

/**
 * Decision 1093: who may see a settings-search result. A result is offered only when the actor
 * could open it AND change something there, so no search ever shows a setting the person cannot
 * use (no greyed entries). Each catalog entry names the rbac action(s) it needs (any one of
 * them), the console tab it opens, and the module/feature gate of the space; the server stays
 * the authority on every save.
 */
export type SettingsSpace = { enabled_modules?: string[]; enabled_features?: string[] };
export type SettingsActor = {
  actions: readonly string[];
  isSuperadmin: boolean;
  /** The actor's permitted, module-filtered console tabs (staffAccess + filterTabsByEnabledModules). */
  allowedTabs: readonly string[];
  space?: SettingsSpace;
  /** Whether hosting invitations are available here (async; unknown means hidden). */
  hostingAvailable?: boolean;
  /** Stripe Connect exists only on the managed platform (PlatformSettingsPanel `platformHosting`). */
  platformHosting?: boolean;
};
export type SettingsGate = {
  /** Any one of these actions; the superadmin holds every action. Empty means "no action beyond the tab". */
  actions: readonly string[];
  /** The console tab the result opens; it must be in `allowedTabs`. */
  tab: string;
  /** The space's module/feature switch for this setting; absent means always present. */
  when?: (space: SettingsSpace, actor: SettingsActor) => boolean;
};

const SPACE_MANAGER = ["manage_makerspace"] as const;
const modules = (space: SettingsSpace) => space.enabled_modules ?? [];
const anyModule = (...keys: string[]) => (space: SettingsSpace) => keys.some(key => modules(space).includes(key));
const anyCapability = (...keys: string[]) => (space: SettingsSpace) => keys.some(key => capabilityOn(space, key));
/** Twin of `walletCredentials/walletSettingsSection.WALLET_SWITCHES` (not imported: that file pulls in its editor). */
const WALLET_SWITCHES = ["membership.wallet_passes", "events.wallet_passes"];

/** A section of Settings (`/admin/settings/<id>`): the page is the Space Manager's, then each section's own gate.
 *  Mirrors `makerspaceSettingsSections.tsx` and the section builders it spreads; `settingsCatalog.drift.test.tsx`
 *  renders that hook and fails when the two disagree. */
const section = (when?: SettingsGate["when"]): SettingsGate => ({ actions: SPACE_MANAGER, tab: "settings", when });

export const SECTION_GATES: Readonly<Record<string, SettingsGate>> = {
  "public-page": section(), general: section(), branding: section(), "public-stats": section(), features: section(),
  lending: section(anyCapability("loans.enabled")),
  membership: section(anyModule("membership", "presence")),
  units: section(anyModule("membership")),
  groupings: section(anyModule("membership")),
  eligibility: section(),
  "guest-passes": section(anyCapability("membership.guest_passes")),
  "visitor-waiver": section(space => capabilityOn(space, "membership.guest_passes") || modules(space).includes("presence")),
  community: section(anyCapability("membership.minors", "membership.volunteer_credit", "membership.join_funnel")),
  joining: section(anyModule("membership")),
  wallet: section(anyCapability(...WALLET_SWITCHES)),
  eraser: section(anyCapability("cards.photo_cutout")),
  presence: section(anyModule("presence")),
  displays: section(space => modules(space).includes("presence") && (space.enabled_features ?? []).includes("presence.public_display")),
  bookings: section(anyModule("bookings")),
  events: section(anyModule("events")),
  materials: section(anyModule("machines", "machine_service")),
  money: section(), notifications: section(), channels: section(), integrations: section(), health: section(), privacy: section(),
  pricing: section(anyCapability("charges.pricing")),
  hosting: section((_space, actor) => actor.hostingAvailable === true),
  email: section(anyModule("email")),
};

/** Settings that live on a console page (`tab:<tab>[/<view>]`): the tab, plus the action the page's settings need. */
export const TAB_GATES: Readonly<Record<string, SettingsGate>> = {
  security: { actions: SPACE_MANAGER, tab: "security" },
  users: { actions: SPACE_MANAGER, tab: "users" },
  // The template list is narrowed by the server to the areas the actor runs (staffAccess `emailtemplates`).
  emailtemplates: { actions: ["edit_inventory", "manage_printing", "manage_machines", "manage_devices", "manage_events", "manage_bookings", "manage_makerspace"], tab: "emailtemplates" },
  "email-logs": { actions: SPACE_MANAGER, tab: "email-logs" },
  // Connecting Metabase/Grafana is the Space Manager's; view_analytics only reads the dashboards.
  analytics: { actions: SPACE_MANAGER, tab: "analytics" },
  api: { actions: SPACE_MANAGER, tab: "api" },
  audit: { actions: SPACE_MANAGER, tab: "audit" },
  exports: { actions: SPACE_MANAGER, tab: "exports" },
  backups: { actions: SPACE_MANAGER, tab: "backups" },
  usage: { actions: SPACE_MANAGER, tab: "usage" },
  modules: { actions: SPACE_MANAGER, tab: "modules" },
  migration: { actions: [], tab: "migration", when: (_space, actor) => actor.isSuperadmin },
  stocktake: { actions: ["edit_inventory"], tab: "stocktake" },
  // The area settings dialogs (useDomainSettingsDialog): Inventory opens for edit_inventory, Events/Bookings for their manager.
  inventory: { actions: ["edit_inventory"], tab: "inventory" },
  machines: { actions: ["manage_machines"], tab: "machines" },
  events: { actions: ["manage_events"], tab: "events" },
  bookings: { actions: ["manage_bookings"], tab: "bookings" },
  // shopAccess.manage: the shop's own settings view.
  "shop/settings": { actions: ["manage_shop", "manage_makerspace"], tab: "shop" },
  // DonationsArea `canEditProfile`, and only while donations are on.
  "donations/profile": { actions: SPACE_MANAGER, tab: "donations", when: anyCapability("finance.donations") },
};

/** Platform settings (`/admin/platform?section=<key>`): the superadmin on a multi-space deployment. */
const platform = (when?: SettingsGate["when"]): SettingsGate => ({ actions: [], tab: "platform", when: (space, actor) => actor.isSuperadmin && (!when || when(space, actor)) });
export const PLATFORM_GATES: Readonly<Record<string, SettingsGate>> = {
  "sign-in": platform(), sso: platform(), "feature-defaults": platform(), email: platform(), providers: platform(),
  "chat-templates": platform(), "mobile-apps": platform(), wallet: platform(), eraser: platform(), legal: platform(), deployment: platform(),
  stripe: platform((_space, actor) => actor.platformHosting === true),
  "platform-access": { actions: [], tab: "platform-access", when: (_space, actor) => actor.isSuperadmin },
  "platform-security": { actions: [], tab: "platform-security", when: (_space, actor) => actor.isSuperadmin },
  "platform-data": { actions: [], tab: "platform-data", when: (_space, actor) => actor.isSuperadmin },
  "platform-limits": { actions: [], tab: "platform-limits", when: (_space, actor) => actor.isSuperadmin },
};

/** Whether this actor may open (and use) the setting behind `gate` in this space. */
export function settingAllowed(gate: SettingsGate | undefined, actor: SettingsActor): boolean {
  if (!gate || !actor.allowedTabs.includes(gate.tab)) return false;
  if (gate.actions.length && !actor.isSuperadmin && !gate.actions.some(action => actor.actions.includes(action))) return false;
  return !gate.when || gate.when(actor.space ?? {}, actor);
}
