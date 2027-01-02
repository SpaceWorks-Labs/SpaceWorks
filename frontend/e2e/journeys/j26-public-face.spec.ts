import { expect, test, type Page } from "@playwright/test";

import { ownText, EVIDENCE_FIXTURE } from "../helpers";
import { StaffApi, staffConsole, unique } from "../r2";
import { DESK, PHONE, expectNoSideScroll, expectPlainWords, newPerson, space, withFeaturesOff } from "./support-a";
import { ownSpace } from "./support-b";

// J26, what a stranger sees of a space: its page, its legal texts, its closed notice, and the guides. Uses a space of
// its own, because a public handle may change only once in 30 days. public-visibility.spec.ts covers the catalogue.

test.setTimeout(300_000);
const notFound = (page: Page) => page.getByRole("heading", { name: /couldn't find|can't find|not found|isn't available/i }).first();

test("the public page: drafted, previewed, published under a handle, opened by a stranger, taken down", async ({ page, request, browser }) => {
  const own = await ownSpace(request, "Shopfront");
  const other = await ownSpace(request, "Rival");
  const handle = own.slug.replace(/-/g, "").slice(0, 28);
  const story = unique("We mend things together");
  const script = "<script>window.__journey = 1</script>";
  await page.setViewportSize(DESK);
  await staffConsole(page, "settings/public-page", own.manager.account, own.slug);
  const editor = page.getByRole("region", { name: "Public page builder" });
  await expect(editor).toBeVisible({ timeout: 15_000 });
  const visitor = await newPerson(browser, PHONE);

  await test.step("a reserved name is refused; a free one is claimed", async () => {
    const naming = editor.getByRole("region", { name: "Public handle" });
    await naming.getByLabel("Handle").fill("admin");
    await naming.getByRole("button", { name: "Check availability" }).click();
    await expect(naming.getByText("/admin is unavailable.")).toBeVisible({ timeout: 15_000 });
    await naming.getByLabel("Handle").fill(handle);
    await naming.getByRole("button", { name: "Check availability" }).click();
    await expect(naming.getByText(`/${handle} is available.`, { exact: false })).toBeVisible({ timeout: 15_000 });
    await naming.getByRole("button", { name: "Claim handle" }).click();
    await expect(naming.getByText(`Current handle: /${handle}.`, { exact: false })).toBeVisible({ timeout: 15_000 });
  });

  const add = async (section: string) => {
    await editor.getByLabel("New section").selectOption({ label: section });
    await editor.getByRole("button", { name: "Add section" }).click();
    return editor.getByRole("listitem").filter({ has: page.getByRole("heading", { name: new RegExp(`\\. ${section}`) }) }).last();
  };
  await test.step("an image that is too large is refused, a good one is kept", async () => {
    const images = editor.getByRole("region", { name: "Page images" });
    await images.getByLabel("Image description").fill("Our workbench");
    await images.getByLabel("JPEG, PNG or WebP image").setInputFiles({ name: "huge.jpg", mimeType: "image/jpeg", buffer: Buffer.alloc(12 * 1024 * 1024, 1) });
    const upload = images.getByRole("button", { name: "Upload image" });
    if (await upload.isEnabled()) {
      await upload.click();
      await expectPlainWords(images.getByRole("alert").or(editor.getByRole("alert")).first());
    }
    await images.getByLabel("JPEG, PNG or WebP image").setInputFiles(EVIDENCE_FIXTURE);
    await upload.click();
    await expect(images.getByRole("listitem").filter({ hasText: "Our workbench" })).toBeVisible({ timeout: 30_000 });
  });

  await test.step("a text and an image block; the saved draft is not public", async () => {
    const about = await add("About");
    await about.getByLabel(/^Story/).fill(`${story} ${script}`);
    const picture = await add("Image and text");
    await picture.getByRole("combobox", { name: "Image", exact: true }).selectOption({ label: "Our workbench" });
    await picture.getByLabel("Text", { exact: true }).fill("Come and see it.");
    await editor.getByRole("button", { name: "Validate and preview draft" }).click();
    await expect(editor.getByText("Preview validated. This is still a draft.")).toBeVisible({ timeout: 15_000 });
    await editor.getByRole("button", { name: "Save draft" }).click();
    await expect(editor.getByText("Draft saved. Your published page stays unchanged until you publish.")).toBeVisible({ timeout: 15_000 });
    await visitor.goto(`/${handle}`);
    await expect(notFound(visitor)).toBeVisible({ timeout: 15_000 });
    await expect(ownText(visitor, story)).toHaveCount(0);
  });

  await test.step("published: a stranger reads it, and script text is only text", async () => {
    await editor.getByRole("button", { name: "Publish saved draft" }).click();
    await expect(editor.getByText("Latest saved draft published.")).toBeVisible({ timeout: 15_000 });
    await visitor.goto(`/${handle}`);
    await expect(visitor.getByText(story, { exact: false }).first()).toBeVisible({ timeout: 15_000 });
    await expect(visitor.getByRole("img", { name: "Our workbench" }).first()).toBeVisible();
    expect(await visitor.evaluate(() => (window as unknown as { __journey?: number }).__journey), "script text never runs").toBeUndefined();
    await expectNoSideScroll(visitor);
  });

  await test.step("another space cannot take the name, now or after the page is hidden", async () => {
    const taken = async () => (await other.api.get<{ available: boolean }>(`/admin/makerspaces/${other.api.makerspaceId}/public-page/handle-availability/?handle=${handle}`)).available;
    expect(await taken()).toBe(false);
    await editor.getByRole("button", { name: "Unpublish page" }).click();
    await page.getByRole("dialog", { name: "Unpublish this page?" }).getByRole("button", { name: "Unpublish page" }).click();
    await expect(editor.getByText("Page unpublished. Your draft and history are retained.")).toBeVisible({ timeout: 15_000 });
    await visitor.goto(`/${handle}`);
    await expect(notFound(visitor)).toBeVisible({ timeout: 15_000 });
    await expect(ownText(visitor, story)).toHaveCount(0);
    expect(await taken()).toBe(false);
  });
  await visitor.close();
});

test("the space's own privacy text and its closed notice reach visitors, and can be taken back", async ({ page, request, browser }) => {
  const own = await ownSpace(request, "House rules");
  await own.api.setFeatures(["legal.space_pages", "public_site.closed_notice"]);
  const policy = unique("We keep loan records for two years");
  const notice = unique("Closed for repainting");
  const visitor = await newPerson(browser, PHONE);
  await page.setViewportSize(DESK);
  await staffConsole(page, "settings/privacy", own.manager.account, own.slug);
  await page.getByRole("radiogroup", { name: "Page", exact: true }).getByRole("radio", { name: /privacy/i }).click();
  const text = page.getByRole("textbox", { name: /privacy/i });
  await text.fill(`# Our privacy text\n\n${policy}`);
  await page.getByRole("button", { name: "Save page" }).click();
  await expect(ownText(page, "Saved. Visitors see the new text now.")).toBeVisible({ timeout: 15_000 });
  await visitor.goto(`/m/${own.slug}/privacy`);
  await expect(ownText(visitor, policy)).toBeVisible({ timeout: 15_000 });
  await expectNoSideScroll(visitor);

  await test.step("switched off, visitors read the platform's text; back on, the space's own", async () => {
    await withFeaturesOff(own.api, ["legal.space_pages"], async () => {
      await visitor.reload();
      await expect(visitor.getByRole("heading").first()).toBeVisible({ timeout: 15_000 });
      await visitor.waitForLoadState("networkidle");
      await expect(ownText(visitor, policy)).toHaveCount(0);
    });
    await visitor.reload();
    await expect(ownText(visitor, policy)).toBeVisible({ timeout: 15_000 });
  });
  await test.step("return to the default", async () => {
    await page.reload();
    await expect(text).toHaveValue(/Our privacy text/, { timeout: 15_000 });
    await text.fill("");
    await page.getByRole("button", { name: "Save page" }).click();
    await page.getByRole("dialog", { name: "Use the platform's text?" }).getByRole("button", { name: "Use platform text" }).click();
    await expect.poll(async () => { await visitor.reload(); await visitor.getByRole("heading").first().waitFor(); await visitor.waitForLoadState("networkidle"); return ownText(visitor, policy).count(); }, { timeout: 30_000 }).toBe(0);
  });

  await test.step("the closed notice, on and off", async () => {
    await page.goto(`/m/${own.slug}/admin/settings/branding`);
    await page.getByLabel("Notice", { exact: true }).fill(notice);
    await page.getByRole("button", { name: "Save banner" }).click();
    await expect(ownText(page, "Banner saved.")).toBeVisible({ timeout: 15_000 });
    await visitor.goto(`/m/${own.slug}`);
    await expect(ownText(visitor, notice)).toBeVisible({ timeout: 15_000 });
    await withFeaturesOff(own.api, ["public_site.closed_notice"], async () => {
      await visitor.reload();
      await expect(visitor.getByRole("heading").first()).toBeVisible({ timeout: 15_000 });
      await visitor.waitForLoadState("networkidle");
      await expect(ownText(visitor, notice)).toHaveCount(0);
    });
    await page.getByLabel("Notice", { exact: true }).fill("");
    await page.getByRole("button", { name: "Save banner" }).click();
    await expect(ownText(page, "Banner saved.")).toBeVisible({ timeout: 15_000 });
    await visitor.reload();
    await expect(visitor.getByRole("heading").first()).toBeVisible({ timeout: 15_000 });
    await visitor.waitForLoadState("networkidle");
    await expect(ownText(visitor, notice)).toHaveCount(0);
  });
  await visitor.close();
});

for (const [size, viewport] of [["phone", PHONE], ["desktop", DESK]] as const) {
  test(`the guides a stranger can read: help, docs, features, about and stats (${size})`, async ({ request, browser }) => {
    const staff = await StaffApi.open(request);
    await staff.patch(`/admin/makerspace/${staff.makerspaceId}/public-stats-settings`, { enabled: true });
    const visitor = await newPerson(browser, viewport);
    await visitor.goto("/help");
    const search = visitor.getByLabel("Search the guide");
    await search.fill("zzqxv");
    await expect(ownText(visitor, "No article matches. Try other words, or look through all sections.")).toBeVisible();
    await search.fill("account");
    const hits = visitor.getByRole("list", { name: "Search results" }).getByRole("link");
    await expect(hits.first()).toBeVisible();
    const title = (await hits.first().innerText()).split("\n")[0].trim();
    await hits.first().click();
    await expect(visitor.getByRole("heading", { level: 1, name: title })).toBeVisible({ timeout: 15_000 });
    await expectNoSideScroll(visitor);
    const inside = visitor.getByRole("main").getByRole("link").first();
    const target = new URL((await inside.getAttribute("href"))!, visitor.url());
    await inside.click();
    await expect.poll(() => new URL(visitor.url()).pathname).toBe(target.pathname);
    await expect(notFound(visitor)).toHaveCount(0);
    for (const path of ["/docs", "/features", "/about", space("stats")]) {
      await visitor.goto(path);
      await expect(visitor.getByRole("heading", { level: 1 }).first(), path).toBeVisible({ timeout: 15_000 });
      await expect(notFound(visitor), path).toHaveCount(0);
      await expectNoSideScroll(visitor);
    }
    await visitor.close();
  });
}
