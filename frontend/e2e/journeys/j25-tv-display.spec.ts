import { expect, test, type Page } from "@playwright/test";

import { alerts, ownText, statuses } from "../helpers";
import { StaffApi, memberApi, staffConsole, unique } from "../r2";
import { DESK, expectOff, expectPlainWords, newMember, newPerson, secondSpace, withFeaturesOff, withModuleOff } from "./support-a";
import { space } from "./support-b";

// J25, the TV by the door. r3-ux-a-kiosk-display.spec.ts only opens the unpaired screen.

const TV = { width: 1920, height: 1080 };
type Display = { id: number; name: string; online: boolean };

/** The code a person reads from the TV and types at the desk. */
async function readCode(tv: Page): Promise<string> {
  await expect(tv.getByRole("heading", { name: "Pair this screen" })).toBeVisible({ timeout: 20_000 });
  const text = await tv.getByRole("region", { name: "Pair this screen" }).getByText(/^Pairing code/).innerText();
  return text.replace("Pairing code", "").trim();
}

test("a TV is paired, shows who chose to be seen, survives a cut and a restart, and is unpaired", async ({ page, request, browser }) => {
  test.setTimeout(300_000);
  const staff = await StaffApi.open(request);
  await staff.installModules("presence", "membership");
  await staff.setFeatures(["presence.public_display"]);
  const base = `/admin/makerspace/${staff.makerspaceId}`;
  await staff.patch(`${base}/presence-sessions/privacy`, { show_names: true, allow_personal_opt_out: true });
  const open = await newMember(staff, "Paloma");
  const shy = await newMember(staff, "Quentin");
  const openApi = await memberApi(request, open.account);
  await openApi.put("/member/profile", { headline: "Builds kites" });
  await openApi.post("/member/profile/handle", { handle: open.account.username.slice(0, 30) });

  const tv = await newPerson(browser, TV);
  await page.setViewportSize(DESK);
  const name = unique("Door screen");
  await tv.goto("/display");
  const code = await readCode(tv);
  const pair = async (value: string) => {
    await page.getByLabel("Pairing code").fill(value);
    await page.getByRole("button", { name: "Pair screen" }).click();
  };

  await test.step("a wrong code is refused in plain words", async () => {
    await staffConsole(page, "settings/displays");
    await page.getByLabel("Screen name").first().fill(name);
    await pair(code === "ZZZZZZ" ? "YYYYYY" : "ZZZZZZ");
    await expectPlainWords(alerts(page).first());
    await expect(tv.getByRole("heading", { name: "Pair this screen" })).toBeVisible();
  });
  await test.step("the right code turns the TV on by itself", async () => {
    await pair(code);
    await expect(page.getByRole("list", { name: "Paired screens" }).getByText(name).first()).toBeVisible({ timeout: 15_000 });
    await expect(tv.getByRole("heading", { name: "Here now" })).toBeVisible({ timeout: 30_000 });
    await expect(ownText(tv, code, { exact: true })).toHaveCount(0);
  });
  const screens = async () => (await staff.get<{ displays: Display[] }>(`${base}/presence-displays`)).displays;
  const screen = (await screens()).find((row) => row.name === name)!;

  await test.step("the code works once, here and in another space", async () => {
    const other = await secondSpace(request);
    await other.installModules("presence");
    await other.setFeatures(["presence.public_display"]);
    for (const api of [staff, other]) {
      const again = await api.call("POST", `/admin/makerspace/${api.makerspaceId}/presence-displays`, { code, name: "Second", panels: ["here_now"] }, false);
      expect(again.status, "a used code pairs nothing").toBeGreaterThanOrEqual(400);
      expect(again.status).toBeLessThan(500);
    }
    expect((await screens()).filter((row) => row.name === "Second")).toEqual([]);
  });

  await test.step("someone with an open profile is named; someone without one is only counted", async () => {
    for (const person of [open, shy]) {
      await staff.post(`${base}/presence-sessions/check-in`, { account_id: person.userId, status: "working", duration_minutes: 60 });
    }
    // Soft: a fault here still fails the journey, and the network, unpairing and switch-off steps are read as well.
    await expect.soft(tv.getByText("Paloma", { exact: false }).first()).toBeVisible({ timeout: 45_000 });
    await expect.soft(ownText(tv, /\+ \d+ more here/)).toBeVisible({ timeout: 45_000 });
    await expect(ownText(tv, "Quentin")).toHaveCount(0);
    await expect(ownText(tv, shy.account.username)).toHaveCount(0);
  });

  await test.step("a cut in the network is shown and heals; a restart keeps the pairing", async () => {
    await tv.context().setOffline(true);
    try { await expect(statuses(tv).filter({ hasText: "Reconnecting…" })).toBeVisible({ timeout: 60_000 }); }
    finally { await tv.context().setOffline(false); }
    await expect(statuses(tv).filter({ hasText: "Reconnecting…" })).toHaveCount(0, { timeout: 60_000 });
    const restarted = await browser.newContext({ viewport: TV, storageState: await tv.context().storageState() });
    const again = await restarted.newPage();
    await again.goto("/display");
    await expect(again.getByRole("heading", { name: "Here now" })).toBeVisible({ timeout: 30_000 });
    await restarted.close();
  });

  await test.step("Unpair sends the TV back to a new code", async () => {
    await page.goto(space("admin/settings/displays"));
    const row = page.getByRole("list", { name: "Paired screens" }).getByRole("listitem").filter({ hasText: name }).first();
    await row.getByRole("button", { name: /^Unpair/ }).click();
    await page.getByRole("dialog", { name: "Unpair this screen?" }).getByRole("button", { name: "Unpair" }).click();
    expect(await readCode(tv), "a new code, not the used one").not.toBe(code);
    await expect.poll(async () => (await screens()).some((entry) => entry.id === screen.id)).toBe(false);
  });

  await test.step("switched off, the open desk page says why no screen can be paired and the TV shows nobody", async () => {
    // Paired again first: a TV that shows a code has nobody to hide.
    await page.getByLabel("Screen name").first().fill(name);
    await pair(await readCode(tv));
    await expect(page.getByRole("list", { name: "Paired screens" }).getByText(name).first()).toBeVisible({ timeout: 15_000 });
    await expect(tv.getByRole("heading", { name: "Here now" })).toBeVisible({ timeout: 45_000 });
    const gone = async () => {
      await page.goto(space("admin/settings/displays"));
      await expect(ownText(page, "This settings page isn't available")).toBeVisible({ timeout: 15_000 });
      await expect(page.getByRole("button", { name: "Pair screen" })).toHaveCount(0);
    };
    await withFeaturesOff(staff, ["presence.public_display"], async () => {
      // The open page reads its list again every 30 seconds.
      await expect(page.getByText("Turn on public displays to pair a screen or make a screen link.").first()).toBeVisible({ timeout: 60_000 });
      await expect(page.getByRole("button", { name: "Pair screen" })).toBeDisabled();
      await expect(tv.getByRole("heading", { name: "Here now" })).toHaveCount(0, { timeout: 60_000 });
      await expect(ownText(tv, "Paloma", { exact: false })).toHaveCount(0);
      await gone();
    });
    await withModuleOff(staff, "presence", async () => {
      await expectOff(staff, `${base}/presence-displays`);
      await gone();
    });
  });
  await tv.close();
});
