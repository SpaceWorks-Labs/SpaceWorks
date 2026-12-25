import { expect, test, type Page } from "@playwright/test";

import { ownText, SEED, alerts } from "../helpers";
import { StaffApi, isoIn, localInput, memberArea, publishedEvent, registerByApi, rowsOf, spaceClock, staffConsole, unique, type EventRow } from "../r2";
import {
  DESK, PHONE, apiUrl, expectAudit, expectNoSideScroll, expectPlainWords, newPerson, withFeaturesOff,
} from "./support-a";
import { mailCount, memberPage, moreAction, openSection, space, verifiedMember, waitUntilOver } from "./support-b";

// J20, what happens around an event: a series with a pass, the event website, mail to registrants, feedback and
// certificates. Registering, tickets and the check-in desk are r2-event-registration.spec.ts.

type Registration = { id: number; name: string; email: string; status: string };

test.setTimeout(300_000);

const day = (offset: number) => localInput(isoIn(offset * 24)).slice(0, 10);

async function registrations(staff: StaffApi, eventId: number) {
  return rowsOf(await staff.get<{ results: Registration[] }>(`/admin/events/${eventId}/registrations/`));
}

test("a four-date series sells a pass that puts its holder on every date", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  await staff.setFeatures(["events.series_passes", "events.orders", "charges.enabled", "charges.events"], ["payments.events"]);
  const member = await verifiedMember(request, staff, "PassHolder");
  const title = unique("Evening classes");

  await page.setViewportSize(DESK);
  await staffConsole(page, "events");
  await page.getByRole("button", { name: "New series", exact: true }).first().click();
  await page.getByLabel("Series title").fill(title);
  await page.getByLabel("First local date").fill(day(7));
  await page.getByLabel("Local start time").fill("18:00");
  await page.getByLabel("Duration (minutes)").fill("90");
  await page.getByLabel("Repeats").selectOption({ label: "Weekly" });
  await page.getByRole("radio", { name: "After a number of dates" }).check();
  await page.getByRole("spinbutton", { name: "Number of dates", exact: true }).fill("4");
  await page.getByLabel("Public occurrences").check();
  const created = page.waitForResponse((response) => response.url().endsWith("/event-series/") && response.request().method() === "POST", { timeout: 20_000 });
  await page.getByRole("button", { name: "Create series", exact: true }).click();
  const { series } = await (await created).json() as { series: { id: number } };

  await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "Publish series…" }).click();
  await page.getByRole("dialog", { name: "Publish recurring series" }).getByRole("button", { name: "Publish series" }).click();
  await expect.poll(async () => (await staff.get<{ status: string }>(`/admin/event-series/${series.id}/`)).status, { timeout: 15_000 }).toBe("published");

  await openSection(page, "Passes");
  const passes = page.getByRole("region", { name: "Series passes" });
  await passes.getByLabel("Name").fill("All four evenings");
  await passes.getByLabel("Price").fill("0");
  await passes.getByRole("button", { name: "Add pass" }).click();
  await expect(passes.getByText("All four evenings")).toBeVisible();

  const phone = await memberPage(browser, member, `series/${series.id}/passes`);
  await phone.getByRole("radio", { name: /All four evenings/ }).check();
  await expect(phone.getByRole("heading", { name: "Covers 4 dates" })).toBeVisible();
  await expectNoSideScroll(phone);
  await phone.getByRole("button", { name: "Buy this pass" }).click();
  await expect(phone.getByRole("button", { name: "Buy this pass" })).toBeHidden({ timeout: 20_000 });

  const dates = rowsOf(await staff.get<{ results: EventRow[] }>(`/admin/event-series/${series.id}/occurrences/`));
  expect(dates).toHaveLength(4);
  for (const date of dates) {
    const mine = (await registrations(staff, date.id)).filter((row) => row.email === member.account.email);
    expect(mine.map((row) => row.status), `one place on ${date.id}`).toEqual(["registered"]);
  }

  await withFeaturesOff(staff, ["events.series_passes"], async () => {
    await phone.goto(space(`member/series/${series.id}/passes`));
    await expect(ownText(phone, "Passes for this series are not on sale.")).toBeVisible({ timeout: 15_000 });
    expect((await registrations(staff, dates[0].id)).some((row) => row.email === member.account.email), "a place already bought stays").toBe(true);
  });
  await phone.close();
});

test("the event website shows its schedule and speaker once released, and nothing before that", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events");
  await staff.setFeatures(["events.website"]);
  const starts = isoIn(5 * 24);
  const event = await publishedEvent(staff, unique("Open day"), { starts_at: starts, ends_at: new Date(Date.parse(starts) + 2 * 3_600_000).toISOString() });
  // Sessions are typed on the event's clock and have to lie inside the event.
  const clock = await spaceClock(staff);
  const visitor = await newPerson(browser, PHONE);
  const site = `events/${event.public_token}`;

  await visitor.goto(space(`${site}/schedule`));
  await expect(ownText(visitor, "Page not found.")).toBeVisible({ timeout: 15_000 });

  await page.setViewportSize(DESK);
  await staffConsole(page, `events?event=${event.id}&eventTab=website`);
  await page.getByRole("button", { name: "Add section" }).click();
  const speaker = page.getByRole("group", { name: "Section 1", exact: true });
  await speaker.getByLabel("Type").selectOption({ label: "Speaker" });
  await speaker.getByLabel("Slug").fill("mara-lindt");
  await speaker.getByLabel("Title").fill("Mara Lindt");
  await speaker.getByLabel("Text", { exact: true }).fill("Builds looms from scrap bicycles.");
  await speaker.getByLabel("Visibility").selectOption({ label: "Published" });
  await page.getByRole("button", { name: "Add session" }).click();
  const session = page.getByRole("group", { name: "Session 1", exact: true });
  await session.getByLabel("Session slug").fill("weaving");
  await session.getByLabel("Session title").fill("Weaving with bicycles");
  await session.getByLabel("Start", { exact: true }).fill(clock(starts));
  await session.getByLabel("End", { exact: true }).fill(clock(new Date(Date.parse(starts) + 3_600_000).toISOString()));
  await session.getByRole("checkbox", { name: "Mara Lindt" }).check();
  await session.getByLabel("Session visibility").selectOption({ label: "Published" });
  await page.getByRole("button", { name: "Save website" }).click();
  await expect(ownText(page, "Website unreleased")).toBeVisible();
  await expect(page.getByRole("button", { name: "Release saved draft" })).toBeEnabled({ timeout: 15_000 });

  await visitor.reload();
  await expect(ownText(visitor, "Page not found.")).toBeVisible({ timeout: 15_000 });
  await expect(ownText(visitor, "Weaving with bicycles")).toHaveCount(0);

  await page.getByRole("button", { name: "Release saved draft" }).click();
  await expect(ownText(page, "Website released")).toBeVisible({ timeout: 15_000 });

  await visitor.reload();
  await expect(visitor.getByRole("heading", { name: "Event schedule" })).toBeVisible({ timeout: 15_000 });
  await visitor.getByRole("link", { name: "Weaving with bicycles" }).click();
  await expect(visitor).toHaveURL(/\/sessions\/weaving$/);
  await expect(visitor.getByRole("heading", { name: "Weaving with bicycles" }).first()).toBeVisible();
  await visitor.getByRole("link", { name: "Mara Lindt" }).first().click();
  await expect(visitor).toHaveURL(/\/speakers\/mara-lindt$/);
  await expect(visitor.getByRole("region", { name: "Speaker profile" })).toContainText("Builds looms from scrap bicycles.");
  await expectNoSideScroll(visitor);
  const feed = await request.get(apiUrl(`/public/${SEED.slug}/events-calendar.ics`));
  expect(feed.status()).toBe(200);
  expect((await feed.text()).replace(/\r?\n[ \t]/g, "")).toContain(event.title);

  await withFeaturesOff(staff, ["events.website"], async () => {
    await visitor.goto(space(`${site}/schedule`));
    await expect(ownText(visitor, "Page not found.")).toBeVisible({ timeout: 15_000 });
    await visitor.goto(space(site));
    await expect(visitor.getByRole("heading", { name: event.title }).first()).toBeVisible({ timeout: 15_000 });
  });
  await visitor.close();
});

test("a mail to registrants reaches each of them once and nobody who cancelled", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership", "email");
  await staff.setFeatures(["events.broadcasts"]);
  const [going, alsoGoing, cancelled] = [await verifiedMember(request, staff, "Going"), await verifiedMember(request, staff, "AlsoGoing"),
    await verifiedMember(request, staff, "Cancelled")];
  const event = await publishedEvent(staff, unique("Repair evening"));
  for (const person of [going, alsoGoing, cancelled]) await registerByApi(person.api, event);
  const gone = (await registrations(staff, event.id)).find((row) => row.email === cancelled.account.email)!;
  await cancelled.api.post(`/member/makerspaces/${staff.makerspaceId}/event-registrations/${gone.id}/cancel/`, {});

  const subject = unique("Bring a screwdriver");
  const since = new Date();
  await page.setViewportSize(DESK);
  await staffConsole(page, `events?event=${event.id}&eventTab=broadcasts`);
  const panel = page.getByRole("region", { name: "Event broadcasts" });
  await panel.getByLabel("Subject").fill(subject);
  await panel.getByRole("textbox", { name: "Message" }).fill("We start at six. Please bring **one screwdriver**.");
  await panel.getByRole("button", { name: /^Save (draft|and review)$/ }).click();
  await panel.getByRole("button", { name: "Preview audience and message" }).click();
  await expect(panel.getByText("2 eligible recipients at this revision")).toBeVisible({ timeout: 15_000 });
  await panel.getByRole("button", { name: "Send test to myself" }).click();
  await expect(ownText(panel, "Test queued for your own verified address.")
    .or(ownText(panel, "Test was skipped by your delivery preferences or address eligibility."))).toBeVisible({ timeout: 15_000 });
  const send = panel.getByRole("button", { name: "Send now" });
  await expect(send).toBeDisabled();
  await panel.getByRole("checkbox", { name: "I confirm this message and 2 recipients" }).check();
  await send.click();
  await expect(panel.getByRole("button", { name: "Undo send" })).toBeVisible();

  for (const person of [going, alsoGoing]) {
    await expect.poll(() => mailCount(person.account.email, subject, since), { message: `mail for ${person.name}`, timeout: 60_000 }).toBe(1);
  }
  const { results } = await staff.get<{ results: { id: number; subject: string; status: string }[] }>(`/admin/events/${event.id}/broadcasts/`);
  const campaign = results.find((row) => row.subject === subject)!;
  await expect.poll(async () => (await staff.get<{ results: { id: number; status: string }[] }>(`/admin/events/${event.id}/broadcasts/`))
    .results.find((row) => row.id === campaign.id)?.status, { timeout: 60_000 }).not.toMatch(/draft|scheduled|queued|sending/);
  expect(mailCount(cancelled.account.email, subject, since), "someone who cancelled is left alone").toBe(0);
  for (const person of [going, alsoGoing]) expect(mailCount(person.account.email, subject, since), "one mail each").toBe(1);

  await withFeaturesOff(staff, ["events.broadcasts"], async () => {
    await staffConsole(page, `events?event=${event.id}&eventTab=broadcasts`);
    await expect(page.getByRole("heading", { name: event.title }).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("region", { name: "Event broadcasts" })).toHaveCount(0);
  });
});

async function prepareSurvey(page: Page, event: EventRow, anonymous: boolean) {
  await staffConsole(page, `events?event=${event.id}&eventTab=feedback`);
  await page.getByLabel("Feedback template").selectOption({ label: "Quick pulse" });
  await page.getByRole("button", { name: "Apply template" }).click();
  await expect(page.getByLabel("Survey title")).toHaveValue("Quick pulse", { timeout: 15_000 });
  const certificates = page.getByLabel("Require an attended member and issue an attendance certificate");
  if (await certificates.isChecked()) await certificates.uncheck();
  const privately = page.getByRole("checkbox", { name: /^Anonymous: keep answers with no link to the person/ });
  await privately.setChecked(anonymous);
  await page.getByRole("button", { name: "Save survey" }).click();
  await page.getByRole("button", { name: "Open responses" }).click();
  await expect(page.getByRole("button", { name: "Close responses" })).toBeVisible({ timeout: 15_000 });
}

test("after the event: feedback with and without a name, then certificates that can be checked and withdrawn", async ({ page, request, browser }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("events", "membership");
  await staff.setFeatures(["events.anonymous_feedback", "events.certificate_designer"]);
  const came = await verifiedMember(request, staff, "Came");
  const missed = await verifiedMember(request, staff, "Missed");
  // Both events end while the staff side is being set up, so nothing here is backdated behind the server's back.
  const times = { starts_at: new Date(Date.now() + 45_000).toISOString(), ends_at: new Date(Date.now() + 90_000).toISOString() };
  const named = await publishedEvent(staff, unique("Named feedback"), times);
  const nameless = await publishedEvent(staff, unique("Nameless feedback"), times);
  for (const person of [came, missed]) await registerByApi(person.api, named);
  await registerByApi(came.api, nameless);
  for (const event of [named, nameless]) {
    const row = (await registrations(staff, event.id)).find((item) => item.email === came.account.email)!;
    await staff.post(`/admin/event-registrations/${row.id}/mark-attended/`, { source: "online" });
  }

  await page.setViewportSize(DESK);
  await prepareSurvey(page, named, false);
  await prepareSurvey(page, nameless, true);
  await waitUntilOver(times.ends_at);
  await staffConsole(page, `events?event=${named.id}`);
  await moreAction(page, "Complete event");
  await page.getByRole("dialog", { name: "Complete event" }).getByRole("button", { name: "Complete", exact: true }).click();
  await expect.poll(async () => (await staff.get<EventRow>(`/admin/events/${named.id}/`)).status).toBe("completed");

  await test.step("a visitor answers the anonymous form from the public link; no person is stored", async () => {
    const visitor = await newPerson(browser, PHONE);
    await visitor.goto(space(`events/${nameless.public_token}/feedback`));
    await expect(ownText(visitor, "We don't store who sent this.")).toBeVisible({ timeout: 15_000 });
    await visitor.getByRole("button", { name: "Submit feedback" }).click();
    // The browser itself refuses the empty form; that nothing was stored is what the single response below shows.
    await expect(visitor.getByRole("button", { name: "Submit feedback" })).toBeVisible();
    await expect(visitor.getByRole("heading", { name: "Thank you" })).toHaveCount(0);
    await visitor.getByRole("radio", { name: "4", exact: true }).check();
    await visitor.getByLabel(/What could we improve\?/).fill("More chairs.");
    await expectNoSideScroll(visitor);
    await visitor.getByRole("button", { name: "Submit feedback" }).click();
    await expect(visitor.getByRole("heading", { name: "Thank you" })).toBeVisible();
    await expect(ownText(visitor, "Your response was recorded.")).toBeVisible();
    await visitor.close();
    const { results } = await staff.get<{ results: { identity: unknown; answers: unknown }[] }>(`/admin/events/${nameless.id}/feedback-responses/`);
    expect(results).toHaveLength(1);
    expect(JSON.stringify(results[0].answers)).toContain("More chairs.");
    expect(JSON.stringify(results[0].identity ?? null)).not.toMatch(/@|[A-Za-z]+ Journey/);
  });

  await test.step("a member answers with their name; other answers later are refused, and so is someone who never came", async () => {
    const phone = await newPerson(browser, PHONE);
    await memberArea(phone, "", came.account);
    const form = space(`events/${named.public_token}/feedback`);
    for (const [score, outcome] of [["5", "sent"], ["1", "refused"]] as const) {
      await phone.goto(form);
      await phone.getByRole("radio", { name: score, exact: true }).check();
      await phone.getByRole("button", { name: "Submit feedback" }).click();
      if (outcome === "sent") await expect(phone.getByRole("heading", { name: "Thank you" })).toBeVisible({ timeout: 15_000 });
      else await expect(phone.getByRole("alert").filter({ hasText: "Feedback was already sent for this registration with different answers." })).toBeVisible();
    }
    await phone.close();
    const absent = await newPerson(browser, PHONE);
    await memberArea(absent, "", missed.account);
    await absent.goto(form);
    await absent.getByRole("radio", { name: "3", exact: true }).check();
    await absent.getByRole("button", { name: "Submit feedback" }).click();
    await expect(absent.getByRole("heading", { name: "Thank you" })).toHaveCount(0);
    await expectPlainWords(alerts(absent).first());
    await absent.close();
    const { results } = await staff.get<{ results: { answers: unknown }[] }>(`/admin/events/${named.id}/feedback-responses/`);
    expect(results).toHaveLength(1);
    expect(JSON.stringify(results[0].answers)).toContain("5");
  });

  await staffConsole(page, `events?event=${named.id}&eventTab=certificates`);
  const designer = page.getByRole("region", { name: "Certificate designer" });
  await expect(designer).toBeVisible({ timeout: 15_000 });
  await test.step("staff preview the PDF, save the design and issue to the one person who came", async () => {
    await designer.getByRole("button", { name: "Preview exact PDF" }).click();
    await expect(designer.getByTitle("Certificate PDF preview")).toBeVisible({ timeout: 45_000 });
    await designer.getByRole("button", { name: "Close the preview" }).click();
    await designer.getByRole("button", { name: "Save the default design" }).click();
    await expect(ownText(designer, "Design saved.")).toBeVisible({ timeout: 15_000 });
    await designer.getByText("Issue certificates", { exact: true }).first().click();
    await designer.getByRole("checkbox", { name: /^Attendance\./ }).check();
    await designer.getByRole("button", { name: "Preview recipients" }).click();
    await expect(designer.getByText("1 will receive a certificate", { exact: false })).toBeVisible({ timeout: 15_000 });
    const recipients = designer.getByRole("table", { name: "Recipients and their certificate kind" });
    await expect(recipients).toContainText("Came");
    await expect(recipients).not.toContainText("Missed");
    await designer.getByRole("checkbox", { name: /^Let anyone with the link or QR code check these certificates/ }).check();
    await designer.getByRole("checkbox", { name: "Issue 1 certificate as listed." }).check();
    await designer.getByRole("button", { name: "Issue certificates" }).click();
    await expect(designer.getByText(/^Done: 1 of 1 issued/)).toBeVisible({ timeout: 90_000 });
  });

  const holder = await memberPage(browser, came, "events/history");
  const card = holder.getByRole("list", { name: "My certificates" }).getByRole("listitem").filter({ hasText: named.title });
  const checkPage = await newPerson(browser, PHONE);
  await test.step("the member downloads it and anyone with the link sees that it is valid", async () => {
    await expect(card).toBeVisible({ timeout: 15_000 });
    const file = Promise.race([holder.waitForEvent("download"), holder.context().waitForEvent("page")]);
    await card.getByRole("button", { name: "Download PDF" }).click();
    expect(await file).toBeTruthy();
    const address = await card.getByRole("link", { name: "Verification page" }).getAttribute("href");
    const url = new URL(address!);
    await checkPage.goto(url.pathname + url.search);
    await expect(ownText(checkPage, "Valid.", { exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(ownText(checkPage, named.title)).toBeVisible();
    await expect(ownText(checkPage, "The holder has not chosen to show their name here.")).toBeVisible();
    await expect(ownText(checkPage, came.account.email)).toHaveCount(0);
  });

  await test.step("staff withdraw it: the check page says so, and the record is still there", async () => {
    await designer.getByRole("button", { name: "Revoke", exact: true }).click();
    await page.getByRole("dialog", { name: "Revoke this certificate?" }).getByRole("button", { name: "Revoke" }).click();
    await expect(designer.getByText("Revoked", { exact: true })).toBeVisible({ timeout: 15_000 });
    await checkPage.reload();
    await expect(ownText(checkPage, "Withdrawn.", { exact: true })).toBeVisible({ timeout: 15_000 });
    await holder.reload();
    await expect(card.getByText("The organisers withdrew this certificate. Contact them if this looks wrong.")).toBeVisible({ timeout: 15_000 });
    const { results } = await staff.get<{ results: { id: number; status: string; revocation_reason: string }[] }>(`/admin/events/${named.id}/certificates/issued/`);
    expect(results).toHaveLength(1);
    expect(results[0]).toMatchObject({ status: "revoked", revocation_reason: "staff_revoked" });
    await expectAudit(staff, "event.certificate_revoked", results[0].id);
  });
  await holder.close();
  await checkPage.close();

  await withFeaturesOff(staff, ["events.certificate_designer"], async () => {
    await staffConsole(page, `events?event=${named.id}&eventTab=certificates`);
    await expect(page.getByText(named.title).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole("region", { name: "Certificate designer" })).toHaveCount(0);
  });
});
