import { expect, test, type Page } from "@playwright/test";

import { ownText, EVIDENCE_FIXTURE, SEED } from "../helpers";
import { StaffApi, memberApi, memberArea, rowsOf, staffConsole, unique } from "../r2";
import {
  DESK, PHONE, expectAudit, expectNoSideScroll, expectOff, expectStaffPageGone, fromMenu, makeReadyToBorrow, newMachineManager, newMember, newPerson, newStaff,
  space, withModuleOff,
} from "./support-a";

// J14: a machine manager adds a machine, a member sends a job with a file, a quote goes back and forth, the job runs
// and is handed over with its pickup code. r2-machine-job.spec and machine-journey.spec pin the price arithmetic and
// the double completion through the API; here every step is on the screen.

type Queue = { queue_id: number; machine_type_id: number; name: string };
type MachineRow = { id: number; name: string };
type Job = { id: number; title: string; status: string; pickup_code?: string };
type Charge = { id: number; subject_type: string; subject_id: number; amount: string; status: string };

const TICKS = [/^I'll collect it within 14 days/, /^I understand jobs can fail/, /^I own this design/];

/** One triangle in binary STL: the smallest file the server's own format check accepts. */
function model() {
  const bytes = Buffer.alloc(134);
  bytes.writeUInt32LE(1, 80);
  for (const offset of [92, 108, 124]) bytes.writeFloatLE(1, offset);
  return { name: "journey.stl", mimeType: "model/stl", buffer: bytes };
}

/** The seeded minute queue, priced at 2.00 a minute plus 5.00, always quoted, paid when done. */
async function pricedQueue(staff: StaffApi): Promise<Queue> {
  await staff.installModules("machines", "machine_service", "membership", "presence");
  await staff.setFeatures(["machines.job_requests", "machines.job_quotes", "charges.enabled", "charges.machines"],
    ["payments.machines", "charges.pricing", "charges.discounts", "billing.tax", "machines.pay_before_pickup"]);
  const queue = (await staff.get<Queue[]>(`/public/${SEED.slug}/machine-jobs/types`)).find((row) => row.name === "E2E minute service queue");
  expect(queue, "No service queue. Seed with `manage.py seed_e2e`.").toBeTruthy();
  await staff.put(`/admin/makerspaces/${staff.makerspaceId}/machine-types/${queue!.machine_type_id}/job-settings`, {
    accepts_job_requests: true, file_groups: ["fab-3dprint"], quote_mode: "always", payment_timing: "completion",
  });
  await staff.put(`/admin/makerspace/${staff.makerspaceId}/machine-type-pricing/${queue!.machine_type_id}`, {
    payment_enabled: true, rate_per_unit: "2.000", flat_fee: "5.000",
  });
  return queue!;
}

const board = (queue: Queue) => `machines/${queue.machine_type_id}/board`;
const card = (page: Page, title: string) => page.getByRole("listitem").filter({ hasText: title });

test("a job goes from a file to the member's hands, with a quote, a charge and a pickup code", async ({ browser, request }) => {
  test.setTimeout(480_000);
  const staff = await StaffApi.open(request);
  const queue = await pricedQueue(staff);
  const manager = await newMachineManager(request, staff, "Machines", queue.machine_type_id);
  const operator = await newMachineManager(request, staff, "Operator", queue.machine_type_id);
  const counter = await newStaff(request, staff, "Pickup desk", "handover");
  const person = await newMember(staff, "Maker");
  const memberSide = await makeReadyToBorrow(staff, person);
  const machineName = unique("Journey printer");
  const title = unique("Journey bracket");
  const desk = await newPerson(browser, DESK);
  const member = await newPerson(browser, PHONE);
  const pickup = await newPerson(browser, PHONE);
  let jobId = 0;
  const status = async () => (await memberSide.get<Job>(`/member/machine-jobs/${jobId}`)).status;
  try {
    await test.step("the manager adds a machine with an operator and a guide", async () => {
      await staffConsole(desk, `machines/${queue.machine_type_id}`, manager.account);
      await desk.getByRole("button", { name: "Add machine", exact: true }).first().click();
      const add = desk.getByRole("dialog", { name: "Add machine" });
      await add.getByLabel("Machine name").fill(machineName);
      await add.getByRole("button", { name: "Add machine", exact: true }).click();
      await expect(ownText(add, `${machineName} was created. Photo and warranty details are optional.`)).toBeVisible({ timeout: 15_000 });
      await add.getByRole("button", { name: "Done", exact: true }).last().click();
      const drawer = desk.getByRole("dialog", { name: machineName });
      await drawer.getByRole("tab", { name: "Operators" }).click();
      const choice = drawer.getByRole("combobox", { name: "Member", exact: true });
      const option = choice.getByRole("option", { name: new RegExp(operator.account.username) });
      await expect(option).toHaveCount(1, { timeout: 15_000 });
      await choice.selectOption(await option.getAttribute("value"));
      await drawer.getByRole("button", { name: "Add", exact: true }).click();
      await expect(drawer.getByText(operator.account.username).first()).toBeVisible({ timeout: 15_000 });
      await drawer.getByRole("tab", { name: "Documents" }).click();
      await drawer.getByLabel("File", { exact: true }).setInputFiles(EVIDENCE_FIXTURE);
      await drawer.getByRole("button", { name: "Upload", exact: true }).click();
      await expect(ownText(drawer, "evidence.jpg")).toBeVisible({ timeout: 20_000 });
    });
    const machine = rowsOf(await staff.get<{ results: MachineRow[] }>(`/admin/makerspace/${staff.makerspaceId}/machines`)).find((row) => row.name === machineName);
    expect(machine, "the machine exists").toBeTruthy();

    await test.step("the member sends the job, and the form stops a wrong file and a missing tick", async () => {
      await memberArea(member, "", person.account);
      await member.goto(space("machine-jobs/new"));
      await member.getByRole("radio", { name: new RegExp(queue.name) }).check();
      await member.getByRole("button", { name: "Next: files" }).click();
      const files = member.getByLabel("Design files", { exact: true });
      await files.setInputFiles({ name: "journey.exe", mimeType: "application/octet-stream", buffer: Buffer.from("no") });
      await expect(member.getByText("This machine doesn't take .exe files.").first()).toBeVisible();
      await expect(member.getByRole("button", { name: "Next: details" })).toBeDisabled();
      await member.getByRole("button", { name: "Remove journey.exe" }).click();
      await files.setInputFiles(model());
      await member.getByRole("button", { name: "Next: details" }).click();
      await member.getByLabel("Title", { exact: true }).fill(title);
      await member.getByRole("button", { name: "Next: confirm" }).click();
      for (const tick of TICKS.slice(0, 2)) await member.getByRole("checkbox", { name: tick }).check();
      await expect(ownText(member, "Tick all three to send your request.")).toBeVisible();
      await expect(member.getByRole("button", { name: "Send request" })).toBeDisabled();
      await member.getByRole("checkbox", { name: TICKS[2] }).check();
      await expectNoSideScroll(member);
      await member.getByRole("button", { name: "Send request" }).click();
      await expect(member.getByRole("heading", { name: title })).toBeVisible({ timeout: 30_000 });
    });
    const mine = rowsOf(await memberSide.get<Job[] | { results: Job[] }>("/member/machine-jobs")).filter((row) => row.title === title);
    expect(mine, "one job was made").toHaveLength(1);
    jobId = mine[0].id;

    await test.step("accepting a priced job turns into a quote, and it cannot start before the member agrees", async () => {
      await desk.goto(space(`admin/${board(queue)}`));
      await card(desk, title).getByRole("button", { name: "Accept", exact: true }).click();
      const accept = desk.getByRole("dialog", { name: `Accept job: ${title}` });
      await accept.getByLabel("Estimated minutes").fill("30");
      await accept.getByRole("button", { name: "Accept job" }).click();
      const quote = desk.getByRole("dialog", { name: `Send quote: ${title}` });
      await expect(ownText(quote, "This machine type needs a quote the member approves first. Send a quote instead.")).toBeVisible({ timeout: 15_000 });
      await quote.getByLabel("Estimated minutes").fill("30");
      await quote.getByRole("button", { name: "Send quote" }).click();
      await expect(quote).toBeHidden({ timeout: 15_000 });
      expect(await status()).toBe("quoted");
      await expect(card(desk, title).getByRole("button", { name: "Start", exact: true })).toHaveCount(0);
      const early = await staff.call("POST", `/admin/machine-service/requests/${jobId}/start`, { machine_id: machine!.id }, false);
      expect(early.status, "no start before the quote is approved").toBe(409);
      await member.reload();
      await expect(member.getByRole("heading", { name: "Your quote" })).toBeVisible({ timeout: 15_000 });
      await member.getByRole("button", { name: "Approve quote" }).click();
      await expect.poll(status).toBe("accepted");
    });

    await test.step("the job runs and finishes", async () => {
      await desk.reload();
      await card(desk, title).getByRole("button", { name: "Start", exact: true }).click();
      const start = desk.getByRole("dialog", { name: `Start job: ${title}` });
      await start.getByRole("combobox", { name: "Machine", exact: true }).selectOption(String(machine!.id));
      await start.getByRole("button", { name: "Start job" }).click();
      await expect.poll(status).toBe("in_progress");
      await card(desk, title).getByRole("button", { name: "Complete", exact: true }).click();
      const complete = desk.getByRole("dialog", { name: `Complete job: ${title}` });
      await complete.getByLabel("Actual minutes").fill("20");
      await complete.getByLabel("Pickup place").fill("Shelf B");
      await complete.getByRole("button", { name: "Complete job" }).click();
      await expect.poll(status).toBe("completed");
      const charges = rowsOf(await staff.get<{ results: Charge[] }>(`/admin/makerspace/${staff.makerspaceId}/payments`))
        .filter((row) => row.subject_type === "machine_service_request" && row.subject_id === jobId);
      expect(charges, "one job, one charge").toHaveLength(1);
      expect(charges[0].amount).toBe("45.00");
    });

    await member.reload();
    await expect(member.getByRole("heading", { name: "Ready to collect" })).toBeVisible({ timeout: 15_000 });
    await expect(member.getByText("Shelf B").first()).toBeVisible();
    const code = (await member.getByRole("img", { name: /^QR code of pickup code / }).getAttribute("alt"))!.replace("QR code of pickup code ", "");
    await expect(ownText(member, code, { exact: true })).toBeVisible();

    await test.step("the counter hands it over against the code, once", async () => {
      await staff.enableFeatures("machines.pay_before_pickup");
      await staffConsole(pickup, "handover", counter.account);
      await pickup.getByLabel("Search by requester").fill(person.account.username);
      await expect(ownText(pickup, title)).toBeVisible({ timeout: 15_000 });
      await pickup.getByRole("button", { name: "Hand over" }).first().click();
      const hand = pickup.getByRole("dialog", { name: `Hand over: ${title}` });
      await hand.getByLabel("Pickup code").fill(code === "AAAA" ? "BBBB" : "AAAA");
      await hand.getByRole("button", { name: "Mark collected" }).click();
      await expect(ownText(hand, "That pickup code does not match this job. Check it with the member and try again.")).toBeVisible({ timeout: 15_000 });
      await hand.getByLabel("Pickup code").fill(code);
      await hand.getByRole("button", { name: "Mark collected" }).click();
      await expect(ownText(hand, /^This job’s charge must be paid before pickup\./)).toBeVisible({ timeout: 15_000 });
      expect(await status(), "unpaid work stays on the shelf").toBe("completed");
      await staff.setFeatures([], ["machines.pay_before_pickup"]);
      await hand.getByRole("button", { name: "Mark collected" }).click();
      await expect(hand).toBeHidden({ timeout: 15_000 });
      expect(await status()).toBe("collected");
      await expectNoSideScroll(pickup);
      const again = await staff.call("POST", `/admin/machine-service/requests/${jobId}/collect`, { pickup_code: code }, false);
      expect(again.status, "a code is used once").toBe(409);
      await expectAudit(staff, "machine_service.collected", jobId, counter.userId);
    });
  } finally {
    await staff.setFeatures([], ["machines.pay_before_pickup"]);
    await desk.context().close();
    await member.context().close();
    await pickup.context().close();
  }
});

test("staff can ask for changes or turn a job down, and the member reads why", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  const queue = await pricedQueue(staff);
  const person = await newMember(staff, "Hopeful maker");
  const side = await makeReadyToBorrow(staff, person);
  const title = unique("Journey too big");
  const staged = await side.post<{ file_id: number; upload: { url: string; method?: string; headers?: Record<string, string>; fields?: Record<string, string> } }>(
    `/public/${SEED.slug}/machine-jobs/uploads`, { queue_id: queue.queue_id, filename: "journey.stl", content_type: "model/stl", kind: "model" });
  const sent = staged.upload.method === "PUT"
    ? await request.put(staged.upload.url, { data: model().buffer, headers: staged.upload.headers })
    : await request.post(staged.upload.url, { multipart: { ...staged.upload.fields, file: model() } });
  expect(sent.ok(), "the design reached storage").toBe(true);
  const job = await side.post<Job>(`/public/${SEED.slug}/machine-jobs`, {
    queue_id: queue.queue_id, title, description: "", file_ids: [staged.file_id], copies: 1,
    acknowledgements: { pickup_policy: true, failure_policy: true, own_content: true },
  });
  const desk = await newPerson(browser, DESK);
  const member = await newPerson(browser, PHONE);
  try {
    await staffConsole(desk, board(queue));
    await fromMenu(desk, card(desk, title), "Reject");
    const reject = desk.getByRole("dialog", { name: `Reject job: ${title}` });
    await reject.getByLabel("Explanation for the member").fill("Longer than our bed.");
    await reject.getByRole("button", { name: "Reject job" }).click();
    await expect(reject).toBeHidden({ timeout: 15_000 });
    await memberArea(member, `machine-jobs/${job.id}`, person.account);
    await expect(ownText(member, "This job wasn't approved.")).toBeVisible({ timeout: 15_000 });
    await expect(member.getByText("Longer than our bed.").first()).toBeVisible();
    const stranger = await memberApi(request, (await newMember(staff, "Curious")).account);
    expect((await stranger.call("GET", `/member/machine-jobs/${job.id}`, undefined, false)).status, "a job is private to its owner").toBe(404);
  } finally {
    await desk.context().close();
    await member.context().close();
  }
});

test("without job service the machines stay, and without machines both are gone", async ({ page, browser, request }) => {
  test.setTimeout(240_000);
  const staff = await StaffApi.open(request);
  const queue = await pricedQueue(staff);
  const visitor = await newPerson(browser, PHONE);
  try {
    await staffConsole(page, "machines");
    await withModuleOff(staff, "machine_service", async () => {
      await expectOff(staff, `/public/${SEED.slug}/machine-jobs/types`);
      await expectStaffPageGone(page, "handover");
      await page.goto(space(`admin/machines/${queue.machine_type_id}`));
      await expect(page.getByRole("button", { name: "Add machine", exact: true }).first()).toBeVisible({ timeout: 15_000 });
      await expect(ownText(page, "Queue board", { exact: true })).toHaveCount(0);
      await visitor.goto(space("machine-jobs/new"));
      await expect(ownText(visitor, "Online machine requests aren't available here. Ask space staff for help.")).toBeVisible({ timeout: 15_000 });
    });
    await withModuleOff(staff, "machines", async () => {
      await expectOff(staff, `/admin/makerspace/${staff.makerspaceId}/machines`);
      await expectStaffPageGone(page, "machines");
    });
  } finally { await visitor.context().close(); }
});
