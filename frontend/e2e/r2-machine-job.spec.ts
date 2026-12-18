import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, memberApi, memberArea, rowsOf, unique } from "./r2";

// MOD-2B machine journey: a member requests a job on a priced machine type, the Space Manager sends a quote, the
// member approves it on the job page with the digest they were shown, staff start and complete the job, and the
// charge is recorded against the member. The member's steps run in the browser; setup and staff steps use the API.
// The standard e2e seed provides a dedicated minute-metered queue for this workflow.

type Queue = { queue_id: number; machine_type_id: number; name: string; file_groups: string[]; is_printer: boolean };
type Upload = { file_id: number; upload: { url: string; method?: string; headers?: Record<string, string>; fields?: Record<string, string> } };
type Machine = { id: number; machine_type: number | { id: number } };
type Job = { id: number; status: string; quote: { total: string; currency: string; digest: string } | null };
type PaymentRow = { id: number; amount: string; currency: string; status: string };
type StaffPaymentRow = PaymentRow & { subject_type: string; subject_id: number };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a member requests a job, staff quote it, the member approves and the charge is recorded", async ({ page, request }) => {
  const staff = await StaffApi.open(request);
  const member = await memberApi(request);
  await staff.installModules("machines", "machine_service", "membership", "presence");
  await staff.setFeatures(["machines.job_requests", "machines.job_quotes", "charges.enabled", "charges.machines"], ["payments.machines", "charges.pricing", "charges.discounts", "billing.tax"]);

  const queues = await member.get<Queue[]>(`/public/${SEED.slug}/machine-jobs/types`);
  const queue = queues.find(row => row.name === "E2E minute service queue" && !row.is_printer && row.file_groups.includes("fab-3dprint"));
  expect(queue, "seed_e2e must publish the minute-metered queue for a 3D design").toBeDefined();
  await staff.put(`/admin/makerspaces/${staff.makerspaceId}/machine-types/${queue!.machine_type_id}/job-settings`, {
    accepts_job_requests: true, file_groups: ["fab-3dprint"], quote_mode: "always", payment_timing: "completion",
  });

  await staff.put(`/admin/makerspace/${staff.makerspaceId}/machine-type-pricing/${queue!.machine_type_id}`, {
    payment_enabled: true, rate_per_unit: "2.000", flat_fee: "5.000",
  });
  const title = unique("E2E quoted job");

  const { active } = await member.get<{ active: boolean }>(`/public/${SEED.slug}/presence-sessions/current`);
  const borrowerId = active ? undefined : (await staff.membershipOf()).user.id;
  const deskPresence = `/admin/makerspace/${staff.makerspaceId}/presence-sessions`;
  if (borrowerId !== undefined) {
    await staff.post(`${deskPresence}/check-in`, { account_id: borrowerId, status: "visiting", duration_minutes: 60 });
  }

  let quotedTotal = 0;
  try {
    // A single valid triangle in binary STL format, staged and attached through the same API as the form.
    const model = Buffer.alloc(134);
    model.writeUInt32LE(1, 80);
    model.writeFloatLE(1, 92);
    model.writeFloatLE(1, 108);
    model.writeFloatLE(1, 124);
    const staged = await member.post<Upload>(`/public/${SEED.slug}/machine-jobs/uploads`, {
      queue_id: queue!.queue_id, filename: "triangle.stl", content_type: "model/stl", kind: "model",
    });
    const upload = staged.upload;
    const uploaded = upload.method === "PUT"
      ? await request.put(upload.url, { data: model, headers: upload.headers })
      : await request.post(upload.url, { multipart: {
        ...upload.fields, file: { name: "triangle.stl", mimeType: "model/stl", buffer: model },
      } });
    expect(uploaded.ok(), await uploaded.text()).toBe(true);

    const created = await member.post<{ id: number }>(`/public/${SEED.slug}/machine-jobs`, {
      queue_id: queue!.queue_id, title, description: "Quote journey", file_ids: [staged.file_id], copies: 1,
      acknowledgements: { pickup_policy: true, failure_policy: true, own_content: true },
    });
    const jobId = created.id;

    await test.step("staff send a quote priced by the rate card", async () => {
      const quoted = await staff.post<Job>(`/admin/machine-service/requests/${jobId}/quote`, { estimated_minutes: 30 });
      expect(quoted.status).toBe("quoted");
      const ownJob = await member.get<Job>(`/member/machine-jobs/${jobId}`);
      expect(ownJob.status).toBe("quoted");
      expect(ownJob.quote).toMatchObject({ total: "65.00", currency: "usd", digest: expect.any(String) });
      quotedTotal = Number(ownJob.quote!.total);
    });

    await test.step("the member sees the quote and approves it", async () => {
      await memberArea(page, `machine-jobs/${jobId}`);
      await expect(page.getByRole("heading", { name: "Your quote" })).toBeVisible();
      await page.getByRole("button", { name: "Approve quote" }).click();
      await expect.poll(async () => (await member.get<Job>(`/member/machine-jobs/${jobId}`)).status,
        { message: "the approved quote moves the job into the queue" }).toBe("accepted");
    });

    const machines = await staff.get<Machine[] | { results: Machine[] }>(`/admin/makerspace/${staff.makerspaceId}/machines`);
    const rows = Array.isArray(machines) ? machines : machines.results;
    const machine = rows.find((row) => (typeof row.machine_type === "number" ? row.machine_type : row.machine_type.id) === queue!.machine_type_id);
    expect(machine, "the seeded queue has an assigned machine").toBeDefined();

    await test.step("staff start and complete the job", async () => {
      await staff.post(`/admin/machine-service/requests/${jobId}/start`, { machine_id: machine!.id });
      const done = await staff.post<Job>(`/admin/machine-service/requests/${jobId}/complete`, { actual_minutes: 20, consumptions: [] });
      expect(done.status).toBe("completed");
    });

    await test.step("the charge is recorded against the member and never exceeds the quote", async () => {
      const payments = await staff.get<StaffPaymentRow[] | { results: StaffPaymentRow[] }>(`/admin/makerspace/${staff.makerspaceId}/payments`);
      const charges = rowsOf(payments).filter(row => row.subject_type === "machine_service_request" && row.subject_id === jobId);
      expect(charges).toHaveLength(1);
      const [charge] = charges;
      expect(charge).toMatchObject({ amount: "45.00", currency: "usd", status: "pending" });
      expect(Number(charge.amount)).toBeLessThanOrEqual(quotedTotal);
      const own = rowsOf(await member.get<PaymentRow[] | { results: PaymentRow[] }>(`/member/makerspaces/${member.makerspaceId}/payments`));
      expect(own.find(row => row.id === charge.id)).toMatchObject({ amount: charge.amount, status: charge.status });
    });
  } finally {
    if (borrowerId !== undefined) await staff.post(`${deskPresence}/check-out`, { account_id: borrowerId });
  }
});
