// Run with ./scripts/dev.sh e2e ui-overlap. Use the real seed and account roles, open workflow
// surfaces and attach the viewport screenshot and geometry on failures.
import { expect, test as base, type BrowserContext, type Page } from "@playwright/test";

import { SEED } from "../helpers";
import { BASE_URL, blockThirdParty, memberArea, staffConsole, uiSignIn } from "../r2";
import { inspectGeometry } from "./geometry";
import { groups, platformCredentialsReason, type Screen } from "./routes";
import { SeedScreens } from "./seedScreens";
import { hasPlatformCredentials, platformCredentials } from "./seedResources";
import { startAuthenticatorEnrollment } from "./seedMail";

const viewports = [
  { width: 375, height: 812, theme: "light" },
  { width: 768, height: 1024, theme: "light" },
  { width: 1440, height: 900, theme: "light" },
  { width: 1440, height: 900, theme: "dark" },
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
  openPage: async ({ browser, sweep }, use, info) => {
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
      // OS emulation alone leaves the app's explicit default theme light.
      await page.addInitScript(value => localStorage.setItem("makerspace.theme", value), theme);
      return page;
    });
    if (!page) return;
    try {
      if (info.status !== info.expectedStatus && !page.isClosed()) {
        await info.attach("overlap viewport", { body: await page.screenshot({ timeout: 5_000 }), contentType: "image/png" });
      }
    } finally {
      await page.close();
    }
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
  // Some widgets mount a second wave of requests after the lazy panel is in the DOM.
  await expect(page.locator(loading).filter({ visible: true })).toHaveCount(0, { timeout: 45_000 });
}

async function assertScreen(page: Page, screen: Screen, path: string, alternate?: string) {
  const primary = new URL(path, BASE_URL).pathname.replace(/\/$/, "") || "/";
  const alternative = alternate && (new URL(alternate, BASE_URL).pathname.replace(/\/$/, "") || "/");
  await expect(page).toHaveURL(url => [primary, alternative].includes(url.pathname.replace(/\/$/, "") || "/"));
  if (screen.staffTab) {
    await expect(page.locator("[data-app-shell]")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("heading", {
      name: /^(Access denied|Page unavailable|Set up two-step sign-in|This settings page isn't available)$/,
    })).toHaveCount(0);
  }
  if (screen.memberTab) {
    const href = `/m/${SEED.slug}/member/${screen.memberTab === "account" ? "account-portal" : screen.memberTab}`;
    await expect(page.locator(`[data-app-shell="member"] a[aria-current=page][href="${href}"]`).first())
      .toBeAttached({ timeout: 30_000 });
  }
  const missing = page.getByRole("heading", { name: /^(We couldn't find that page|Loan slip not found)$/ });
  if (screen.state === "missing") await expect(missing).toBeVisible();
  else if (screen.state !== "utility") await expect(missing).toHaveCount(0);
  const ready = screen.readyFromSeed ? SEED[screen.readyFromSeed] : screen.ready;
  if (ready) {
    const locator = screen.readyRole === "text" ? page.getByText(ready, { exact: true }) : page.getByRole(screen.readyRole ?? "heading", {
      name: ready, exact: true, ...(screen.readyRole === "tab" ? { selected: true } : {}),
    });
    await expect(locator.first()).toBeVisible({ timeout: 30_000 });
    if (screen.readyDisabled === true) await expect(locator.first()).toBeDisabled();
    if (screen.readyDisabled === false) await expect(locator.first()).toBeEnabled();
  }
}

test.describe.configure({ timeout: 120_000 });
for (const view of viewports) {
  test.describe(`${view.width}×${view.height} ${view.theme}`, () => {
    for (const group of groups) {
      test.describe(group.name, () => {
        for (const screen of group.screens) {
          if (screen.project === "utility") continue;
          test(screen.name, { tag: screen.project === "managed" ? "@managed-overlap" : "@overlap" }, async ({ openPage, sweep }, info) => {
            if (screen.auth === "platform" || screen.fixture === "organization") {
              expect(hasPlatformCredentials, platformCredentialsReason).toBe(true);
            }
            const audience = screen.auth ?? "public";
            const page = await openPage(audience, view);
            const prepared = await sweep.seed.prepare(screen);
            const { redirectedTo, checkInPin, sponsorId } = prepared;
            const path = audience === "enrollment"
              ? await startAuthenticatorEnrollment(page, viewports.indexOf(view) * 2 + info.retry)
              : prepared.path;
            await signIn(page, audience, sweep);
            const url = new URL(path, BASE_URL);
            if (audience === "platform") url.searchParams.set("context", "platform");
            if (screen.providerAttempt === "supabase") {
              await page.addInitScript(() => {
                sessionStorage.setItem("spaceworks.hosted.pending", JSON.stringify({
                  kind: "supabase", slug: "overlap-fake", nonce: "overlap-fake", returnTo: "/",
                }));
              });
            }
            await page.goto(url.href);
            if (screen.stationWork) {
              await page.getByLabel("Station PIN").fill(SEED.kiosk!.station_pin);
              await page.getByRole("button", { name: "Unlock station" }).click();
              await page.getByRole("button", { name: "Start operator shift" }).click();
              await expect(page.getByLabel("Request number")).toBeVisible({ timeout: 30_000 });
            }
            if (screen.eventStationWork) {
              await page.getByLabel("Station PIN").fill(checkInPin);
              await page.getByRole("button", { name: "Unlock station" }).click();
            }
            if (screen.reveal) await page.getByText(screen.reveal, { exact: true }).click();
            if (screen.selectSponsor) {
              const select = page.getByLabel("Assigned sponsor");
              await expect(select.locator(`option[value="${sponsorId}"]`)).toHaveText("Overlap programme sponsor");
              await select.selectOption(sponsorId);
            }
            await settle(page);
            await assertScreen(page, screen, path, redirectedTo);
            if (url.pathname === "/app/auth/github/callback" || url.pathname === "/auth/supabase/callback") {
              await expect(page).toHaveURL(url => !url.search && !url.hash);
            }
            if (view.theme === "dark") await expect(page.locator("html")).toHaveClass(/\bdark\b/);
            else await expect(page.locator("html")).not.toHaveClass(/\bdark\b/);

            const overlay = screen.overlay && (!screen.overlay.belowWidth || view.width < screen.overlay.belowWidth)
              ? screen.overlay : undefined;
            const findings = (await page.evaluate(inspectGeometry)).map(finding => ({ surface: "screen", ...finding }));
            // Preserve the first state even if opening the next surface moves the scroll position.
            if (findings.length && overlay) {
              await info.attach("screen before opening controls", { body: await page.screenshot(), contentType: "image/png" });
            }
            // Sticky/fixed chrome can obscure a reachable control only after scrolling.
            const scrolled = await page.evaluate(() => {
              const initial = window.scrollY;
              window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "instant" });
              return window.scrollY !== initial;
            });
            if (scrolled) {
              const bottom = (await page.evaluate(inspectGeometry)).filter(finding => finding.rule === "obscured-control");
              const seen = new Set(findings.filter(finding => finding.rule === "obscured-control")
                .map(finding => `${finding.selector}\n${finding.other?.selector}`));
              const additional = bottom.filter(finding => !seen.has(`${finding.selector}\n${finding.other?.selector}`));
              findings.push(...additional.map(finding => ({ surface: "bottom of screen", ...finding })));
              if (additional.length) {
                await info.attach("bottom of screen", { body: await page.screenshot(), contentType: "image/png" });
              }
              await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
            }
            if (overlay) {
              const { open, expect: target, openRole = "button", role = "dialog" } = overlay;
              await page.getByRole(openRole, { name: open, exact: true }).first().click();
              await expect(page.getByRole(role, { name: target, exact: true, ...(role === "tab" ? { selected: true } : {}) }).first())
                .toBeVisible({ timeout: 30_000 });
              await settle(page);
              findings.push(...(await page.evaluate(inspectGeometry)).map(finding => ({ surface: String(target), ...finding })));
            }
            if (audience === "enrollment") {
              const confirmed = page.waitForResponse(response => new URL(response.url()).pathname.endsWith("/auth/reauth/enrollment/confirm")
                && response.request().method() === "POST");
              await page.getByRole("button", { name: "Confirm enrollment", exact: true }).click();
              const response = await confirmed;
              expect(response.status()).toBe(200);
              expect(await response.json()).toEqual({ confirmed: true });
              await expect(page.getByRole("link", { name: "Enroll authenticator" })).toBeVisible();
              findings.push(...(await page.evaluate(inspectGeometry)).map(finding => ({ surface: "confirmed", ...finding })));
            }
            expect(findings, `${path}\n${findings.map(finding => JSON.stringify(finding)).join("\n")}`).toEqual([]);
          });
        }
      });
    }
  });
}
