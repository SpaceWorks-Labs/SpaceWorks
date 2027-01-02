import { expect, test, type Page } from "@playwright/test";

import { everyLook } from "./looks";
import { isoIn, staffConsole, unique } from "./r2";
import { DESK, newPerson, newStaff } from "./journeys/support-a";
import { ownSpace } from "./journeys/support-b";

// Decision 2448: where staff send a member mail while e-mail for that family is off, the screen says so. Who may
// change it gets the link; who may not is told who can. A space of this run's own: its e-mail was never set up.

const WORDS = {
  en: {
    note: "E-mail about events is switched off in this space, so people will not get these messages by e-mail.",
    link: "Open the e-mail setting",
    ask: "Someone who manages this space can switch it on.",
  },
  de: {
    note: "E-Mail zu Veranstaltungen ist in diesem Space ausgeschaltet, daher erhalten die Personen diese Nachrichten nicht per E-Mail.",
    link: "E-Mail-Einstellung öffnen",
    ask: "Wer diesen Space verwaltet, kann sie einschalten.",
  },
};

const note = (page: Page) => page.getByRole("note").filter({ hasText: /E-mail|E-Mail/ });

test("the e-mail note has the link for a manager and no link for an event manager", async ({ browser, request }) => {
  test.setTimeout(600_000);
  const own = await ownSpace(request, "Since mail off");
  await own.api.installModules("events");
  const host = await newStaff(request, own.api, "Host", "event_manager");
  const startsAt = isoIn(120, 0);
  const event = await own.api.post<{ id: number }>(`/admin/makerspaces/${own.api.makerspaceId}/events/`, {
    title: unique("Since survey"), description: "E2E.", starts_at: startsAt,
    ends_at: new Date(Date.parse(startsAt) + 3_600_000).toISOString(), is_public: true, capacity: 10,
  });
  await own.api.post(`/admin/events/${event.id}/publish/`, {});
  const tab = `events?event=${event.id}&eventTab=feedback`;

  const manager = await newPerson(browser, DESK);
  const organiser = await newPerson(browser, DESK);
  try {
    await staffConsole(manager, tab, own.manager.account, own.slug);
    // The note belongs to a saved survey that is not open yet.
    await manager.getByRole("button", { name: "Apply template" }).click();
    await expect(manager.getByLabel("Survey title")).not.toHaveValue("", { timeout: 15_000 });
    await manager.getByRole("button", { name: "Save survey" }).click();
    await expect(note(manager)).toBeVisible({ timeout: 15_000 });

    await test.step("the manager has the link", () => everyLook(manager, async ({ locale }) => {
      const words = WORDS[locale];
      await expect(note(manager)).toContainText(words.note, { timeout: 20_000 });
      await expect(note(manager).getByRole("link", { name: words.link })).toBeVisible();
      await expect(note(manager)).not.toContainText(words.ask);
    }));
    await note(manager).getByRole("link", { name: WORDS.en.link }).click();
    await expect(manager).toHaveURL(new RegExp(`/m/${own.slug}/admin/settings`));

    await staffConsole(organiser, tab, host.account, own.slug);
    await test.step("the event manager has no link", () => everyLook(organiser, async ({ locale }) => {
      const words = WORDS[locale];
      await expect(note(organiser)).toContainText(words.note, { timeout: 20_000 });
      await expect(note(organiser)).toContainText(words.ask);
      await expect(note(organiser).getByRole("link")).toHaveCount(0);
    }));
  } finally {
    await manager.context().close();
    await organiser.context().close();
  }
});
