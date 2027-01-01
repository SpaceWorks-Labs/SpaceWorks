import { expect, test } from "@playwright/test";

import { everyLook } from "./looks";
import { StaffApi, staffConsole, unique } from "./r2";
import { DESK, newMachine, newMember, newPerson, newStaff, withFeaturesOff } from "./journeys/support-a";

// Decision 2441: whoever has a work order assigned sees and works it, also without a right over the machine. An
// Inventory Manager (no machine right) is given one order directly and one through a repair issue.

type Issue = { id: number; assignees: { id: number }[] };

const WORDS = {
  en: { jobs: "My jobs", section: "Work orders assigned to you", start: "Start work", hold: "Put on hold", close: "Close work order" },
  de: { jobs: "Meine Aufträge", section: "Dir zugewiesene Arbeitsaufträge", start: "Arbeit starten", hold: "Zurückstellen", close: "Arbeitsauftrag abschließen" },
};
const MACHINE_ON = ["machines.maintenance", "machines.repairs", "machines.issue_reporting"];
const OWN_AREA_OFF = ["inventory.repairs", "inventory.issue_reporting", "inventory.maintenance",
  "bookings.room_repairs", "bookings.issue_reporting", "bookings.room_maintenance"];

test("an assigned person without machine rights works the order, and loses it with the issue", async ({ browser, request }) => {
  test.setTimeout(600_000);
  const staff = await StaffApi.open(request);
  const machine = await newMachine(staff, "Since kiln");
  await staff.enableFeatures(...MACHINE_ON);
  const person = await newStaff(request, staff, "Stockist", "inventory_manager");
  const bystander = await newMember(staff, "Nobody");

  await withFeaturesOff(staff, OWN_AREA_OFF, async () => {
    const base = `/admin/makerspaces/${staff.makerspaceId}`;
    const title = unique("Re-seat the kiln element");
    const order = await staff.post<{ id: number }>(`${base}/work-orders`, { subject_type: "machine", subject_id: machine.id, title });
    await staff.post(`/admin/work-orders/${order.id}/assign`, { assignee_id: person.userId });
    const contact = await staff.post<{ id: number }>(`${base}/technicians`, { person_id: person.userId });
    const carried = unique("Kiln door sticks");
    const issue = await staff.post<Issue>(`${base}/issues`, {
      subject_type: "machine", subject_id: machine.id, title: carried, description: "E2E: found at the kiln.", priority: "normal",
    });
    const assigned = await staff.post<Issue>(`/admin/issues/${issue.id}/assign`, { contact_id: contact.id });
    // A work order nobody gave to them: it must not show.
    const other = unique("Somebody else's order");
    await staff.post(`${base}/work-orders`, { subject_type: "machine", subject_id: machine.id, title: other });
    expect(bystander.userId).not.toBe(person.userId);

    const page = await newPerson(browser, DESK);
    try {
      await staffConsole(page, "repairs", person.account);
      const row = (text: string) => page.getByRole("listitem").filter({ hasText: text });
      await expect(row(title)).toBeVisible({ timeout: 15_000 });
      const tabName = page.getByRole("navigation", { name: "Staff sections" }).getByText("Repairs", { exact: true });
      await expect(tabName.first(), "the Repairs tab is offered").toBeAttached();

      await test.step("only My jobs, in every look", () => everyLook(page, async ({ locale }) => {
        const words = WORDS[locale];
        await expect(page.getByRole("heading", { name: words.jobs, level: 1 })).toBeVisible({ timeout: 20_000 });
        await expect(page.getByRole("heading", { name: words.section })).toBeVisible();
        await expect(row(title).getByRole("button", { name: words.start })).toBeVisible();
        await expect(row(title).getByRole("button", { name: words.close })).toBeVisible();
        await expect(row(carried)).toBeVisible();
        await expect(page.getByText(other)).toHaveCount(0);
        // No queue, technicians or maintenance views beside the list.
        await expect(page.getByRole("main").getByRole("heading", { level: 3 })).toHaveCount(1);
        await expect(page.getByRole("main").getByRole("tablist")).toHaveCount(0);
        await expect(page.getByRole("main").getByRole("radiogroup")).toHaveCount(0);
      }));

      await test.step("start, hold, resume and close", async () => {
        await row(title).getByRole("button", { name: "Start work" }).click();
        await row(title).getByRole("button", { name: "Put on hold" }).click();
        await row(title).getByRole("button", { name: "Resume work" }).click();
        await row(title).getByRole("button", { name: "Close work order" }).click();
        const dialog = page.getByRole("dialog", { name: "Close work order" });
        await dialog.getByLabel("What was done").fill("E2E: element re-seated.");
        await dialog.getByRole("button", { name: "Close work order" }).click();
        await expect(dialog).toBeHidden({ timeout: 15_000 });
        await expect(row(title)).toHaveCount(0);
        await expect(row(carried)).toBeVisible();
      });

      await test.step("taken off the issue, its order is gone and so is the tab", async () => {
        await staff.post(`/admin/issues/${issue.id}/unassign`, { assignment_id: assigned.assignees[0].id });
        await page.reload();
        await expect(page.locator("[data-app-shell]")).toBeVisible({ timeout: 20_000 });
        await expect(page.getByText(carried)).toHaveCount(0);
        await expect(page.getByRole("heading", { name: "Work orders assigned to you" })).toHaveCount(0);
        await expect(tabName).toHaveCount(0);
      });
    } finally {
      await page.context().close();
    }
  });
});
