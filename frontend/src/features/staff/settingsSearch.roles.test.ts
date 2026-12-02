import { readFileSync } from "node:fs";
import { URL as NodeURL } from "node:url";
import { describe, expect, it } from "vitest";

import { FEATURE_DEFINITIONS } from "../../lib/features";
import { ACTION_FAMILIES, ALL_FAMILY_ACTIONS, expandActions, familyRole, type ActionFamily } from "../../test/rbacActionFamilies";
import { getStaffAccess } from "./staffAccess";
import { filterTabsByEnabledModules, TAB_FEATURES, TAB_MODULES } from "./staffTabs";
import { settingsSearchEntries } from "./settingsHubCatalog";

// Decision 1093/1094: the staff-wide settings search, per role, over the ONE catalog.
const schema = JSON.parse(readFileSync(new NodeURL("../../../openapi-schema.json", import.meta.url), "utf8")) as {
  components: { schemas: Record<string, { enum?: string[] }> } };

/** A space with every module and feature on, so only the role decides what is offered. */
const ALL_ON = {
  enabled_modules: [...new Set([...Object.values(TAB_MODULES).flat(), ...FEATURE_DEFINITIONS.flatMap(row => row.parent_module ? [row.parent_module] : []),
    "presence", "email", "request_workflow", "telegram", "payments", "staff_admin", "mobile", "membership"])],
  enabled_features: [...new Set([...FEATURE_DEFINITIONS.map(row => row.key), ...Object.values(TAB_FEATURES).flat(),
    "loans.enabled", "inventory.kiosk", "presence.public_display", "membership.guest_passes", "membership.minors", "membership.wallet_passes",
    "cards.photo_cutout", "charges.pricing", "finance.donations", "legal.space_pages"])],
};

function settingsFor(actions: readonly string[], isSuperadmin = false, space = ALL_ON) {
  const allowedTabs = filterTabsByEnabledModules(getStaffAccess(actions, isSuperadmin, false).allowedTabs, space, actions);
  return settingsSearchEntries({ actions, isSuperadmin, allowedTabs, space }).map(entry => entry.id).sort();
}

const SECTIONS = ["public-page", "general", "branding", "public-stats", "features", "lending", "membership", "units", "groupings",
  "eligibility", "guest-passes", "visitor-waiver", "community", "joining", "wallet", "eraser", "presence", "displays", "bookings", "events",
  "materials", "money", "pricing", "notifications", "channels", "email", "integrations", "health", "privacy"];
const FIELDS = ["field:profile-timezone", "field:profile-currency", "field:profile-country", "field:registered-name",
  "field:public-display-name", "field:space-colours", "field:custom-domain", "field:kiosk-station-name"];
const SPACE_PAGES = ["tab:security", "tab:users", "tab:email-logs", "tab:analytics", "tab:api", "tab:audit", "tab:exports", "tab:backups",
  "tab:usage", "tab:modules", "tab:shop/settings", "tab:donations/profile"];
const AREA_PAGES = ["tab:inventory", "tab:stocktake", "tab:machines", "tab:events", "tab:bookings", "tab:emailtemplates"];

/** What a custom role granted ONLY one family finds when it searches settings (all modules on). */
const FAMILY_SETTINGS: Record<ActionFamily, string[]> = {
  inventory: ["tab:emailtemplates", "tab:inventory", "tab:stocktake"],
  machines: ["tab:emailtemplates", "tab:machines"],
  maintenance: [],
  events: ["tab:emailtemplates", "tab:events"],
  bookings: ["tab:bookings", "tab:emailtemplates"],
  shop: ["tab:shop/settings"],
  money: [],
  // Fundraising runs gifts and campaigns; the non-profit profile is the Space Manager's (DonationsArea canEditProfile).
  donations: [],
  members: [],
  cards: [],
  // staffAccess opens Email templates to device managers (label printers' emails).
  devices: ["tab:emailtemplates"],
  reports: [],
  // manage_makerspace alone: every Settings section and space page, but no area dialog it does not run.
  makerspace: [...SECTIONS, ...FIELDS, ...SPACE_PAGES],
};

describe("the action catalogue drift guard (decision 1094)", () => {
  it("places every role-grantable backend action in exactly one family", () => {
    const backend = schema.components.schemas.RecipientActionsEnum.enum ?? [];
    expect(backend.length).toBeGreaterThan(30);
    expect([...ALL_FAMILY_ACTIONS].sort()).toEqual([...backend].sort());
    expect(new Set(ALL_FAMILY_ACTIONS).size).toBe(ALL_FAMILY_ACTIONS.length);
  });

  it("has an expectation for every family, so a new family cannot be skipped", () => {
    expect(Object.keys(FAMILY_SETTINGS).sort()).toEqual(Object.keys(ACTION_FAMILIES).sort());
  });
});

describe("settings search per single-family custom role (decision 1094)", () => {
  it.each(Object.keys(ACTION_FAMILIES) as ActionFamily[])("%s sees exactly its own area's settings", family => {
    expect(settingsFor(familyRole(family))).toEqual([...FAMILY_SETTINGS[family]].sort());
  });

  it.each(Object.keys(ACTION_FAMILIES).filter(family => family !== "makerspace") as ActionFamily[])(
    "%s never sees a Space Manager setting or platform setting", family => {
      const ids = settingsFor(familyRole(family));
      // A family's own console settings (e.g. the Shop's settings view for the shop family) are its area, not the Space Manager's.
      for (const id of [...SECTIONS, ...FIELDS, ...SPACE_PAGES].filter(id => !FAMILY_SETTINGS[family].includes(id))) {
        expect(ids, `${family} sees ${id}`).not.toContain(id);
      }
      expect(ids.some(id => id.startsWith("platform:"))).toBe(false);
    });
});

describe("settings search per built-in actor (decision 1093)", () => {
  const SPACE_MANAGER = expandActions(["view_inventory", "edit_inventory", "accept_request", "reject_request", "assign_box", "issue_request",
    "issue_direct_loan", "return_request", "upload_evidence", "manage_qr", "manage_printing", "view_audit", "manage_makerspace", "manage_machines",
    "manage_events", "manage_bookings", "manage_member_cards", "manage_devices", "manage_members", "view_finance", "record_payment",
    "record_reimbursement_payout"]);

  it("gives the Space Manager everything for the space, and nothing of the platform", () => {
    expect(settingsFor(SPACE_MANAGER)).toEqual([...SECTIONS, ...FIELDS, ...SPACE_PAGES, ...AREA_PAGES].sort());
  });

  it("gives the Inventory Manager inventory settings only: never printing, staff or makerspace settings", () => {
    const ids = settingsFor(expandActions(ACTION_FAMILIES.inventory));
    expect(ids).toEqual(["tab:emailtemplates", "tab:inventory", "tab:stocktake"]);
    for (const id of ["tab:machines", "materials", "tab:users", "tab:security", "general", "branding"]) expect(ids).not.toContain(id);
  });

  it("gives the Machine Manager only its machine settings", () => {
    expect(settingsFor(expandActions(["manage_machines"]))).toEqual(["tab:emailtemplates", "tab:machines"]);
  });

  it("gives a handover-only role no settings at all", () => {
    expect(settingsFor(["assign_box", "collect_service_request", "issue_direct_loan", "issue_request", "return_request",
      "upload_evidence", "view_inventory"])).toEqual([]);
  });

  it("gives a custom role exactly its granted areas (events + bookings)", () => {
    expect(settingsFor(["manage_events", "manage_bookings"])).toEqual(["tab:bookings", "tab:emailtemplates", "tab:events"]);
  });

  it("gives restricted staff nothing: they hold no actions in the console", () => {
    expect(settingsFor([])).toEqual([]);
  });

  it("gives the superadmin in a space the space's settings plus platform settings and the server move", () => {
    const ids = settingsFor(ALL_FAMILY_ACTIONS, true);
    for (const id of [...SECTIONS, ...SPACE_PAGES, ...AREA_PAGES, "tab:migration", "platform:sign-in", "platform:sso", "platform:providers"]) {
      expect(ids, id).toContain(id);
    }
    // Stripe Connect exists only on a hosted platform; hosting invitations only once availability is known.
    expect(ids).not.toContain("platform:stripe");
    expect(ids).not.toContain("hosting");
  });

  it("follows the space's switches: a module that is off removes its settings", () => {
    const off = { enabled_modules: ["notifications"], enabled_features: [] };
    const ids = settingsFor(SPACE_MANAGER, false, off);
    for (const id of ["lending", "membership", "events", "bookings", "guest-passes", "pricing", "field:kiosk-station-name", "tab:events"]) {
      expect(ids, id).not.toContain(id);
    }
    expect(ids).toContain("general");
  });
});
