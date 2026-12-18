/**
 * Decision 1094: the role matrix is derived from the backend action catalogue, not hand-picked roles.
 *
 * `ACTION_FAMILIES` mirrors `backend/apps/accounts/rbac_actions.py` (`Action`, minus the two
 * ROLE_FORBIDDEN_ACTIONS): every role-grantable action belongs to exactly one area family. The
 * generated contract (`openapi-schema.json` › `RecipientActionsEnum`, the custom-role action enum)
 * is the drift guard: `rbacActionFamilies.test.ts` fails when an action is added there and not
 * placed in a family here, so a new area cannot slip past the per-role matrices silently.
 *
 * Areas the owner listed that have NO action of their own in the catalogue ride on another one, so
 * a custom role cannot be granted them separately: pricing, presence, notifications/channels,
 * procurement (to-buy), modules, staff & roles and the makerspace's own settings all need
 * `manage_makerspace`; ticketing and programme/hackathon/judging are `manage_events`; charges,
 * payments, refunds and settlements are the `money` family; organizations are org-derived
 * authority (no space action).
 */
export const ACTION_FAMILIES = {
  inventory: ["view_inventory", "edit_inventory", "accept_request", "reject_request", "assign_box", "issue_request",
    "issue_direct_loan", "return_request", "upload_evidence", "manage_qr"],
  machines: ["manage_machines", "manage_printing", "collect_service_request"],
  maintenance: ["work_repairs", "run_maintenance", "set_service_state"],
  events: ["manage_events"],
  bookings: ["manage_bookings"],
  shop: ["manage_shop", "sell_shop", "view_shop"],
  money: ["view_finance", "record_payment", "record_reimbursement_payout"],
  donations: ["manage_donations"],
  members: ["manage_members", "manage_member_units", "view_member_units"],
  cards: ["scan_member_cards", "manage_member_cards", "view_id_programmes", "manage_id_programmes", "approve_card_designs"],
  devices: ["manage_devices"],
  reports: ["view_audit", "view_analytics"],
  makerspace: ["manage_makerspace"],
} as const satisfies Record<string, readonly string[]>;

export type ActionFamily = keyof typeof ACTION_FAMILIES;

/** Twin of rbac_actions.IMPLIED_ACTIONS: what `/auth/me` sends once a grant is expanded. */
const IMPLIED: Readonly<Record<string, readonly string[]>> = {
  manage_machines: ["manage_printing", "collect_service_request"],
  manage_member_cards: ["scan_member_cards"],
  manage_members: ["manage_member_cards", "view_member_units"],
  manage_id_programmes: ["view_id_programmes"],
  manage_makerspace: ["manage_id_programmes", "approve_card_designs", "manage_shop", "view_analytics", "manage_donations", "manage_member_units"],
  manage_shop: ["sell_shop", "view_shop"],
  sell_shop: ["view_shop"],
  manage_member_units: ["view_member_units"],
  edit_inventory: ["view_inventory"],
};

/** The expanded actions of a custom role granted exactly `actions`. */
export function expandActions(actions: readonly string[]): string[] {
  const expanded = new Set(actions);
  const pending = [...actions];
  while (pending.length) for (const implied of IMPLIED[pending.pop() as string] ?? []) {
    if (!expanded.has(implied)) { expanded.add(implied); pending.push(implied); }
  }
  return [...expanded].sort();
}

/** A custom role granted only one family, as `/auth/me` reports it. */
export function familyRole(family: ActionFamily): string[] {
  return expandActions(ACTION_FAMILIES[family]);
}

/** Every role-grantable action, in family order. */
export const ALL_FAMILY_ACTIONS: readonly string[] = Object.values(ACTION_FAMILIES).flat();
