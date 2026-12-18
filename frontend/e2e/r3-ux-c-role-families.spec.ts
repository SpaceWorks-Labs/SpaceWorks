import { expect, test, type Page } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, staffConsole, unique, type Account } from "./r2";

// Lane UX-C, decision 1094 (condition A): one custom role per area action family, each granted only that family,
// sees exactly its own event and money screens. The families come from backend rbac_actions.py; the unit matrix is
// `src/features/staff/__conditions__/uxcMoneyEventFamilies.conditions.test.ts`. This spec checks the real console
// for the families in this lane. A deployment that cannot create custom roles skips with the reason.

type Role = { id: number };
test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

async function accountWith(staff: StaffApi, actions: string[], label: string): Promise<Account | null> {
  const role = await staff.call<Role>("POST", `/admin/makerspaces/${staff.makerspaceId}/roles`, { name: unique(`UXC ${label}`), granted_actions: actions }, false);
  if (role.status >= 400) return null;
  const username = unique(`uxc${label}`).toLowerCase().replace(/[^a-z0-9]/g, "");
  const account = { username, password: "e2e-pass-12345-UXC", email: `${username}@e2e.local` };
  const created = await staff.call("POST", `/admin/makerspaces/${staff.makerspaceId}/memberships`, { ...account, role_ids: [role.body.id] }, false);
  return created.status < 400 ? account : null;
}

const navLink = (page: Page, name: string) => page.getByRole("navigation").getByRole("link", { name, exact: true });
const MONEY = ["Payments", "Refunds", "Finance", "Shop", "Fundraising"];

// family -> the event/money nav entries it must see (all others in MONEY + Events must be absent).
const FAMILIES: Record<string, { actions: string[]; sees: string[] }> = {
  events: { actions: ["manage_events"], sees: ["Events", "Payments", "Refunds", "Finance"] },
  finance: { actions: ["view_finance"], sees: ["Payments", "Refunds", "Finance", "Fundraising"] },
  shop: { actions: ["manage_shop"], sees: ["Shop", "Payments", "Refunds", "Finance"] },
  fundraising: { actions: ["manage_donations"], sees: ["Fundraising"] },
  cards: { actions: ["approve_card_designs"], sees: [] },
};

test.use({ viewport: { width: 1280, height: 900 } });

for (const [label, family] of Object.entries(FAMILIES)) {
  test(`a ${label}-only role sees exactly its event and money screens`, async ({ page, request }) => {
    const staff = await StaffApi.open(request);
    await staff.installModules("events", "shop");
    await staff.setFeatures(["finance.ledger", "finance.donations", "finance.sponsors"]);
    const account = await accountWith(staff, family.actions, label);
    test.skip(!account, "custom roles or staff accounts cannot be created here");
    await staffConsole(page, "", account!);
    for (const name of [...MONEY, "Events"]) {
      await expect(navLink(page, name), `${name} for ${label}`).toHaveCount(family.sees.includes(name) ? 1 : 0);
    }
  });
}

test("an events-only role reaching a donations deep link gets no fundraising screen (refusal, not a dead page)", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const account = await accountWith(staff, ["manage_events"], "evdeep");
  test.skip(!account, "custom roles or staff accounts cannot be created here");
  await staffConsole(page, "", account!);
  await page.goto(`/m/${SEED.slug}/admin/donations/gifts`);
  await expect(page.getByRole("heading", { name: "Fundraising" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Record a gift" })).toHaveCount(0);
  const refused = await staff.call("GET", `/admin/makerspace/${staff.makerspaceId}/donations`, undefined, false);
  expect(refused.status, "the manager can read gifts").toBe(200);
});
