// aud-a11y F2: axe (WCAG 2.2 AA) on every screen the ui-overlap sweep lists, light and dark at desktop width and once
// at phone width, where wide tables overflow and `scrollable-region-focusable` can fire. Navigation, sign-in and
// settling are copied from e2e/ui-overlap/overlap.spec.ts (which stays untouched); the screen list is `a11yScreens`,
// which src/test/a11yRoutes.test.ts holds equal to every non-utility screen in `groups`.
import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type BrowserContext, type Page } from "@playwright/test";

import { SEED } from "../helpers";
import { BASE_URL, blockThirdParty, memberArea, staffConsole, uiSignIn } from "../r2";
import { platformCredentialsReason, type Screen } from "../ui-overlap/routes";
import { SeedScreens } from "../ui-overlap/seedScreens";
import { hasPlatformCredentials, platformCredentials } from "../ui-overlap/seedResources";
import { startAuthenticatorEnrollment } from "../ui-overlap/seedMail";
import { a11yScreens } from "./allRoutes";

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const viewports = [
  { width: 1440, height: 900, theme: "light" },
  { width: 1440, height: 900, theme: "dark" },
  { width: 375, height: 812, theme: "light" },
] as const;

type Audience = NonNullable<Screen["auth"]> | "public";
type View = typeof viewports[number];
type Sweep = { seed: SeedScreens; contexts: Map<Audience, BrowserContext>; signedIn: Set<Audience> };
const test = base.extend<{ openPage: (audience: Audience, view: View) => Promise<Page> }, { sweep: Sweep }>({
  sweep: [async ({ playwright }, use) => {
    const request = await playwright.request.newContext();
    const contexts = new Map<Audience, BrowserContext>();
    await use({ seed: new SeedScreens(request), contexts, signedIn: new Set() });
    await Promise.all([...contexts.values()].map(context => context.close()));
    await request.dispose();
  }, { scope: "worker" }],
  openPage: async ({ browser, sweep }, use) => {
    let page: Page | undefined;
    await use(async (audience, { width, height, theme }) => {
      let context = sweep.contexts.get(audience);
      const fresh = !context;
      if (!context) {
        context = await browser.newContext({ baseURL: BASE_URL, locale: "en-US" });
        sweep.contexts.set(audience, context);
      }
      page = await context.newPage();
      if (fresh) await blockThirdParty(page);
      await page.setViewportSize({ width, height });
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await page.addInitScript(value => localStorage.setItem("makerspace.theme", value), theme);
      return page;
    });
    if (page && !page.isClosed()) await page.close();
  },
});

async function signIn(page: Page, audience: Audience, sweep: Sweep) {
  if (audience === "public" || sweep.signedIn.has(audience)) return;
  if (audience === "staff") await staffConsole(page, "dashboard");
  if (audience === "member") await memberArea(page);
  if (audience === "assigned") await uiSignIn(page, await sweep.seed.assignedAccount(),
    "/admin/assigned-events", page.getByRole("heading", { name: "Assigned resources" }));
  if (audience === "handover") await uiSignIn(page, await sweep.seed.handoverAccount(),
    "/guest-admin/dashboard", page.locator("[data-app-shell]"));
  if (audience === "platform") {
    await page.goto("/admin?context=platform");
    await page.getByLabel("Username or email").fill(platformCredentials.username);
    await page.getByLabel("Password", { exact: true }).fill(platformCredentials.password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.locator("[data-app-shell]")).toBeVisible({ timeout: 20_000 });
  }
  sweep.signedIn.add(audience);
}

const loading = '.sw-box-loader, [aria-label^="Loading"], [aria-busy="true"]';
async function settle(page: Page) {
  await expect(page.locator("#root > *").first()).toBeAttached();
  await expect(page.locator(loading).filter({ visible: true })).toHaveCount(0, { timeout: 45_000 });
  await expect(page.locator("p").filter({ hasText: /^Loading /, visible: true })).toHaveCount(0, { timeout: 45_000 });
  await page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
  });
  await expect(page.locator(loading).filter({ visible: true })).toHaveCount(0, { timeout: 45_000 });
}

async function ready(page: Page, screen: Screen) {
  const name = screen.readyFromSeed ? SEED[screen.readyFromSeed] : screen.ready;
  if (!name) return;
  const locator = screen.readyRole === "text" ? page.getByText(name, { exact: true }) : page.getByRole(screen.readyRole ?? "heading", {
    name, exact: true, ...(screen.readyRole === "tab" ? { selected: true } : {}),
  });
  await expect(locator.first()).toBeVisible({ timeout: 30_000 });
}

test.describe.configure({ timeout: 120_000 });
for (const view of viewports) {
  test.describe(`a11y ${view.width}×${view.height} ${view.theme}`, () => {
    for (const { group, screen } of a11yScreens) {
      // Managed-only screens carry the same tag as in the overlap sweep, so the default project skips them.
      test(`${group}: ${screen.name}`, { tag: screen.project === "managed" ? "@managed-overlap" : "@a11y" }, async ({ openPage, sweep }, info) => {
        if (screen.auth === "platform" || screen.fixture === "organization") {
          expect(hasPlatformCredentials, platformCredentialsReason).toBe(true);
        }
        const audience = screen.auth ?? "public";
        const page = await openPage(audience, view);
        const prepared = await sweep.seed.prepare(screen);
        const path = audience === "enrollment"
          ? await startAuthenticatorEnrollment(page, viewports.indexOf(view) * 2 + info.retry)
          : prepared.path;
        await signIn(page, audience, sweep);
        const url = new URL(path, BASE_URL);
        if (audience === "platform") url.searchParams.set("context", "platform");
        await page.goto(url.href);
        if (screen.stationWork) {
          await page.getByLabel("Station PIN").fill(SEED.kiosk!.station_pin);
          await page.getByRole("button", { name: "Unlock station" }).click();
          await page.getByRole("button", { name: "Start operator shift" }).click();
          await expect(page.getByLabel("Request number")).toBeVisible({ timeout: 30_000 });
        }
        if (screen.eventStationWork) {
          await page.getByLabel("Station PIN").fill(prepared.checkInPin);
          await page.getByRole("button", { name: "Unlock station" }).click();
        }
        if (screen.reveal) await page.getByText(screen.reveal, { exact: true }).click();
        await settle(page);
        await ready(page, screen);
        const results = await new AxeBuilder({ page }).withTags(TAGS).analyze();
        const summary = results.violations
          .map(v => `${v.id}: ${v.help}\n${v.nodes.map(node => `  - ${node.target.join(" ")}`).join("\n")}`).join("\n");
        expect(results.violations, `${path}\n${summary}`).toEqual([]);
      });
    }
  });
}
