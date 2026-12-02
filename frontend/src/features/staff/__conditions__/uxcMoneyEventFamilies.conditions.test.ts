import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { ROOT } from "../../../test/census/source.census-D12";
import { ACTION_FAMILIES, familyRole, type ActionFamily } from "../../../test/rbacActionFamilies";
import { paymentAccess } from "../paymentAccess";
import { getStaffAccess } from "../staffAccess";

// Decision 1094 (condition A): one custom role per area action FAMILY, each granted only that family. The families
// are derived from backend/apps/accounts/rbac_actions.py (every grantable `Action` constant, expanded through
// IMPLIED_ACTIONS exactly like `/auth/me` does), never hand-written. Lane UX-C covers the event and money tabs.
const source = readFileSync(resolve(ROOT, "..", "backend/apps/accounts/rbac_actions.py"), "utf8");
const constants = Object.fromEntries([...source.matchAll(/^\s{4}([A-Z_]+)\s*=\s*"([a-z_]+)"/gm)].map(m => [m[1], m[2]]));
const forbidden = new Set([...(source.match(/ROLE_FORBIDDEN_ACTIONS\s*=\s*frozenset\(\{([\s\S]*?)\}\)/)?.[1] ?? "")
  .matchAll(/Action\.([A-Z_]+)/g)].map(m => constants[m[1]]));
const implied: Record<string, Set<string>> = {};
const addImplied = (from: string, body: string) => {
  const set = implied[constants[from]] ??= new Set();
  for (const m of body.matchAll(/Action\.([A-Z_]+)/g)) set.add(constants[m[1]]);
};
const dict = source.match(/IMPLIED_ACTIONS\s*=\s*\{([\s\S]*?)\n\}/)?.[1] ?? "";
for (const m of dict.matchAll(/Action\.([A-Z_]+):\s*\{([^}]*)\}/g)) addImplied(m[1], m[2]);
for (const m of source.matchAll(/IMPLIED_ACTIONS\[Action\.([A-Z_]+)\]\s*=\s*([^\n]+)/g)) {
  const own = new RegExp(`IMPLIED_ACTIONS\\[Action\\.${m[1]}\\]\\s*\\|`);
  if (!own.test(m[2])) implied[constants[m[1]]] = new Set();
  addImplied(m[1], m[2].replace(/IMPLIED_ACTIONS\[Action\.[A-Z_]+\]/g, ""));
}
function expand(action: string): string[] {
  const out = new Set([action]); const queue = [action];
  while (queue.length) for (const next of implied[queue.pop()!] ?? []) if (!out.has(next)) { out.add(next); queue.push(next); }
  return [...out].sort();
}
const FAMILIES = Object.values(constants).filter(action => !forbidden.has(action)).sort();
const tabsFor = (action: string) => getStaffAccess(expand(action), false, false).allowedTabs;

// Who may open each event/money tab, as the SERVER answers it: refund_case_access.may_read_queue,
// reconciliation_authority.SUBJECT_ACTIONS, finance_scope.DOMAIN_ACTIONS, payments/donations/gates.py, shop gates.
// `manage_makerspace` is the Space Manager grant, which implies shop, donations, analytics and card approval.
const AREA_CHARGE = ["manage_machines", "manage_bookings", "manage_events", "manage_makerspace", "manage_members",
  "issue_request", "return_request", "manage_shop"];
const EXPECTED: Record<string, string[]> = {
  events: ["manage_events"],
  payments: ["view_finance", "record_payment", ...AREA_CHARGE],
  // Decision 217(b)/259: a handout-only desk (issue/return alone) keeps the narrow counter console, so it settles and
  // releases loan money from Payments rather than the refund queue the server would also let it read.
  refunds: ["view_finance", ...AREA_CHARGE.filter(action => !["issue_request", "return_request"].includes(action))],
  // A record_payment-only role is a handout desk (rbacF6 "keeps cashiers in the handover console"), so it has no
  // Finance tab. Decision 1115 (F-23 fixed): its collection sheet, cash in hand and offline queue live in Payments
  // instead (uxcCashDesk.conditions.test.tsx).
  finance: ["view_finance", "edit_inventory", "manage_machines", "manage_bookings", "manage_events", "manage_shop",
    "manage_makerspace"],
  shop: ["view_shop", "sell_shop", "manage_shop", "manage_makerspace"],
  donations: ["view_finance", "manage_donations", "manage_makerspace"],
  cards: ["manage_members", "manage_member_cards", "scan_member_cards", "view_id_programmes", "manage_id_programmes",
    "approve_card_designs", "manage_makerspace"],
};

describe("event and money tabs per single-family custom role (derived from rbac_actions.py)", () => {
  it("derives the grantable families from the backend file", () => {
    expect(FAMILIES).toEqual(expect.arrayContaining(["manage_events", "view_finance", "record_payment", "manage_shop",
      "sell_shop", "view_shop", "manage_donations", "approve_card_designs", "record_reimbursement_payout"]));
    expect(FAMILIES).not.toContain("manage_staff");
    expect(expand("manage_shop")).toEqual(["manage_shop", "sell_shop", "view_shop"]);
    expect(expand("manage_makerspace")).toEqual(expect.arrayContaining(["manage_donations", "manage_shop", "approve_card_designs"]));
  });

  it.each(Object.entries(EXPECTED))("%s opens for exactly its owning families", (tab, owners) => {
    for (const family of FAMILIES) expect(tabsFor(family).includes(tab), `${tab} for a ${family}-only role`).toBe(owners.includes(family));
  });

  it("gives an events-only role no other area's money and only its own charges' controls", () => {
    const actions = expand("manage_events");
    expect(paymentAccess(actions, false, { subject_type: "event_order", status: "pending" })).toEqual({ record: true, waive: true, refund: true });
    for (const subject of ["booking", "shop_order", "donation", "sponsorship", "loan_deposit", "machine_session"] as const) {
      expect(paymentAccess(actions, false, { subject_type: subject, status: "pending" }), subject).toEqual({ record: false, waive: false, refund: false });
    }
  });

  it("lets cash recording alone settle but never forgive or refund through the gateway", () => {
    const actions = expand("record_payment");
    expect(paymentAccess(actions, false, { subject_type: "event_order", status: "pending" })).toEqual({ record: true, waive: false, refund: false });
    expect(paymentAccess(actions, false, { subject_type: "donation", status: "paid_offline" })).toEqual({ record: true, waive: false, refund: true });
  });

  it("keeps a fundraising-only role inside donations", () => {
    expect([...tabsFor("manage_donations")].sort()).toEqual(["channels", "decisions", "donations"]);
  });
});

// The same matrix per whole AREA family (the shared `rbacActionFamilies` grouping, drift-guarded against the
// generated contract). Pricing has no action of its own: it is Space Manager settings, covered per family by
// settingsSearch.roles.test.ts. Ticketing and programme/hackathon/judging ride on `manage_events`.
const MONEY_TABS = ["events", "bookings", "payments", "refunds", "finance", "shop", "donations", "cards"] as const;
const BY_FAMILY: Record<ActionFamily, readonly (typeof MONEY_TABS)[number][]> = {
  inventory: ["payments", "refunds", "finance"],
  machines: ["payments", "refunds", "finance"],
  maintenance: [],
  events: ["events", "payments", "refunds", "finance"],
  bookings: ["bookings", "payments", "refunds", "finance"],
  shop: ["shop", "payments", "refunds", "finance"],
  money: ["payments", "refunds", "finance", "donations"],
  donations: ["donations"],
  members: ["payments", "refunds", "cards"],
  cards: ["cards"],
  devices: [],
  reports: [],
  makerspace: ["payments", "refunds", "finance", "shop", "donations", "cards"],
};

describe("event and money tabs per whole area family (decision 1094)", () => {
  it("covers every family of the shared grouping", () => {
    expect(Object.keys(BY_FAMILY).sort()).toEqual(Object.keys(ACTION_FAMILIES).sort());
  });

  it.each(Object.entries(BY_FAMILY))("a %s-only role opens exactly %j of the event and money tabs", (family, expected) => {
    const tabs = getStaffAccess(familyRole(family as ActionFamily), false, false).allowedTabs;
    expect(MONEY_TABS.filter(tab => tabs.includes(tab))).toEqual(MONEY_TABS.filter(tab => expected.includes(tab)));
  });

  it("keeps a cash desk (record_payment) on the narrow counter console: Payments, which carries its cash surfaces, and no Finance (F-23 fixed, decision 1115)", () => {
    const desk = ["assign_box", "issue_request", "return_request", "upload_evidence", "view_inventory"];
    for (const actions of [desk, [...desk, "record_payment"], ["record_payment"]]) {
      expect(getStaffAccess(actions, false, false).allowedTabs).not.toContain("finance");
      expect(getStaffAccess(actions, false, false).allowedTabs).toContain("payments");
    }
  });
});
