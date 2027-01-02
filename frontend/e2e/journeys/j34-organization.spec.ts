import { expect, test, type Page } from "@playwright/test";

import { API_URL, ownText } from "../helpers";
import { publishedEvent, uiSignIn, unique } from "../r2";
import { DESK, PHONE, expectNoSideScroll, newPerson } from "./support-a";
import { PLATFORM, confirmIdentity, newVisitorAccount, ownSpace, platformConsole } from "./support-b";

// J34, an organization over two spaces, of which only one is linked. Everything is made by the test itself.
// r3-ux-a-organizations.spec.ts covers the directory's empty states and the signed-out invitation page.

test.setTimeout(300_000);
test.use({ viewport: DESK });
type Organization = { id: number; slug: string; name: string };

/** "Create invitation" with these rights; returns the address shown once. */
async function invite(page: Page, rights: string[]): Promise<string> {
  const section = page.getByRole("region", { name: "Invitations" }).last();
  for (const right of rights) await section.getByRole("checkbox", { name: right, exact: true }).check();
  await section.getByRole("button", { name: "Create invitation" }).click();
  const link = section.getByLabel("Invitation link");
  await confirmIdentity(page, PLATFORM, async () => {
    if (!(await link.isVisible())) await section.getByRole("button", { name: "Create invitation" }).click({ timeout: 5_000 }).catch(() => undefined);
    await expect(link).toBeVisible({ timeout: 15_000 });
  });
  return new URL(await link.inputValue()).pathname;
}

test("an organization is made, linked, joined by link, published, and one person's access ends at once", async ({ page, request, browser }) => {
  const linked = await ownSpace(request, "Linked");
  const apart = await ownSpace(request, "Apart");
  for (const space of [linked, apart]) await space.api.installModules("events", "public_inventory");
  const name = unique("Makers' guild");
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 45);
  const person = await newVisitorAccount(request, "Gita");
  let organization = {} as Organization;
  let link = "";

  await test.step("the platform creates it and links one space", async () => {
    await platformConsole(page, "/admin/organizations");
    await page.getByRole("button", { name: "Create organization" }).first().click();
    await page.getByLabel("Name", { exact: true }).fill(name);
    await page.getByLabel("Slug", { exact: true }).fill(slug);
    await expect(page.getByRole("complementary", { name: "Public page preview" }).getByText(name)).toBeVisible();
    const heading = page.getByRole("heading", { name, level: 1 });
    await page.getByRole("button", { name: "Create organization" }).last().click();
    await confirmIdentity(page, PLATFORM, async () => { await expect(heading).toBeVisible({ timeout: 20_000 }); });
    organization = (await linked.api.get<{ results: Organization[] }>(`/admin/organizations/?search=${slug}`)).results.find((row) => row.slug === slug)!;
    expect(organization.name).toBe(name);
    await page.getByRole("combobox", { name: "Makerspace", exact: true }).selectOption({ label: linked.name });
    await page.getByRole("combobox", { name: "Relationship", exact: true }).selectOption("affiliate");
    await page.getByRole("button", { name: "Link or update relationship" }).click();
    await page.getByRole("dialog", { name: "Change organization reach?" }).getByRole("button", { name: "Confirm" }).click();
    await confirmIdentity(page, PLATFORM, async () => {
      await expect.poll(async () => (await linked.api.get<{ results: { makerspace_name: string }[] }>(
        `/admin/organizations/${organization.id}/makerspaces/`)).results.map((row) => row.makerspace_name)).toEqual([linked.name]);
    });
  });

  await test.step("a one-time link carries exactly the rights that were ticked; a revoked link is dead", async () => {
    await page.reload();
    const spoiled = await invite(page, ["Manage events"]);
    const invitations = page.getByRole("region", { name: "Invitations" }).last();
    await invitations.getByRole("button", { name: /^Revoke…?$/ }).first().click();
    await page.getByRole("dialog", { name: "Revoke invitation?" }).getByRole("button", { name: "Revoke" }).click();
    await expect(invitations.getByText("Revoked", { exact: true }).first()).toBeVisible({ timeout: 15_000 });
    await page.reload();
    link = await invite(page, ["Edit the organization profile", "Manage organization members", "Manage events"]);
    const late = await newVisitorAccount(request, "Late");
    const visitor = await newPerson(browser, PHONE);
    await uiSignIn(visitor, late.account, spoiled, visitor.getByRole("heading", { name: "Join an organization" }));
    await expect(ownText(visitor, "You're in")).toHaveCount(0);
    await expect(visitor.getByText(/revoked|no longer|expired/i).first()).toBeVisible({ timeout: 15_000 });
    await visitor.context().close();
  });

  const guest = await newPerson(browser, DESK);
  const inLinked = `/admin/makerspaces/${linked.api.makerspaceId}/events/`;
  const inApart = `/admin/makerspaces/${apart.api.makerspaceId}/events/`;
  const status = async (path: string) => (await person.api.call("GET", path, undefined, false)).status;
  await test.step("the person signs in on the link and is in; the link does not work again", async () => {
    expect([403, 404]).toContain(await status(inLinked));
    await uiSignIn(guest, person.account, link, guest.getByRole("heading", { name: "You're in" }));
    await expect(guest.getByRole("heading", { name: "You're in" })).toBeVisible({ timeout: 15_000 });
    const second = await newVisitorAccount(request, "Second");
    const other = await newPerson(browser, PHONE);
    await uiSignIn(other, second.account, link, other.getByRole("heading", { name: "Join an organization" }));
    await expect(other.getByText(/already/i).first()).toBeVisible({ timeout: 15_000 });
    await other.context().close();
  });

  await test.step("rights in the linked space come from the organization, and stop there", async () => {
    expect(await status(inLinked)).toBe(200);
    expect([403, 404]).toContain(await status(inApart));
    expect([403, 404], "stock was never granted").toContain(await status(`/admin/makerspace/${linked.api.makerspaceId}/inventory`));
    await guest.getByRole("link", { name: "Open organizations" }).click();
    await expect(guest.getByRole("heading", { name, level: 1 })).toBeVisible({ timeout: 20_000 });
    await expect(guest.getByRole("region", { name: "Memberships" }).getByText(person.name).first()).toBeVisible();
    await expect(guest.getByRole("button", { name: "Link or update relationship" })).toHaveCount(0);
  });

  const event = await publishedEvent(linked.api, unique("Guild evening"), { organization_ids: [organization.id] });
  await test.step("they publish the organization; a stranger finds it with its space and event", async () => {
    await guest.getByRole("checkbox", { name: "Publish this organization profile and its eligible event catalogue" }).check();
    // The directory lists only who also chose to be found, and only where the server offers a directory at all.
    await guest.getByRole("checkbox", { name: "List this organization in the event organizer directory" }).check();
    await guest.getByRole("button", { name: "Save changes" }).first().click();
    await expect.poll(async () => await linked.api.get<{ public_profile_enabled: boolean; is_discoverable: boolean }>(`/admin/organizations/${organization.id}/`))
      .toMatchObject({ public_profile_enabled: true, is_discoverable: true });
    expect((await request.get(`${API_URL}/api/v1/public/organizations/`)).status(),
      "this server has no organization directory: set ORGANIZATION_PUBLIC_DIRECTORY_ENABLED=True on the test stack").toBe(200);
    const stranger = await newPerson(browser, PHONE);
    await stranger.goto("/organizations");
    await stranger.getByLabel("Search organizations").fill(name);
    await stranger.getByRole("link", { name, exact: true }).click();
    await expect(stranger.getByRole("heading", { name, level: 1 })).toBeVisible({ timeout: 15_000 });
    await expect(stranger.getByRole("region", { name: "Linked makerspaces" }).getByText(linked.name).first()).toBeVisible({ timeout: 15_000 });
    await expect(stranger.getByRole("region", { name: "Linked makerspaces" }).getByText(apart.name)).toHaveCount(0);
    await expect(stranger.getByRole("region", { name: "Organization events" }).getByText(event.title).first()).toBeVisible();
    await expectNoSideScroll(stranger);
    await stranger.context().close();
  });

  await test.step("the platform suspends the person: the linked space closes to them at once", async () => {
    await page.reload();
    await page.getByRole("button", { name: `Manage ${person.name}` }).click();
    await page.getByRole("menuitem", { name: /^Suspend…?$/ }).click();
    await page.getByRole("dialog", { name: "Suspend this member?" }).getByRole("button", { name: "Suspend" }).click();
    await confirmIdentity(page, PLATFORM, async () => { await expect(page.getByText("Suspended", { exact: true }).first()).toBeVisible({ timeout: 15_000 }); });
    expect([403, 404]).toContain(await status(inLinked));
    const left = await person.api.call<{ results?: { id: number }[] }>("GET", "/admin/organizations/", undefined, false);
    expect((left.body.results ?? []).map((row) => row.id)).not.toContain(organization.id);
    await guest.goto("/admin/organizations");
    // Something has to stand there before its absence says anything.
    await expect(guest.getByRole("heading").filter({ visible: true }).first()).toBeVisible({ timeout: 20_000 });
    await guest.waitForLoadState("networkidle");
    await expect(guest.getByRole("heading", { name, level: 1 })).toHaveCount(0);
  });

  await test.step("a suspended organization cannot invite anybody", async () => {
    await linked.api.post(`/admin/organizations/${organization.id}/review/`, { decision: "suspend", reason: "Made by a browser journey; suspended by it." });
    await page.reload();
    await expect(ownText(page, "Only active, approved organizations can create invitations.")).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("button", { name: "Create invitation" })).toHaveCount(0);
    const refused = await linked.api.call<{ detail?: string }>("POST", `/admin/organizations/${organization.id}/invitations/`,
      { governance_actions: [], granted_actions: ["manage_events"] }, false);
    expect(refused.status).toBeGreaterThanOrEqual(400);
    expect(refused.status).toBeLessThan(500);
  });
});
