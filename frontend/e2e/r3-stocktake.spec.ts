import { expect, test } from "@playwright/test";

import { SEED } from "./helpers";
import { StaffApi, blockThirdParty, rowsOf } from "./r2";

// Stocktake (stocktake module). A Space Manager starts a count, counts the seeded drill, completes
// it, and the count moves on through approval to applied adjustments. When the space asks for a
// second approver the approval is refused for the same person and the count stays completed; the
// spec accepts either, because that policy is the space's setting, and checks the refusal is a
// clean 4xx rather than a half-applied count.

type Product = { id: number; name: string };
type Stocktake = { id: number; status: string; lines?: Array<{ product: number | null; counted_quantity: number | null }> };
type Page<T> = { results: T[] };

test.beforeEach(async ({ page }) => { await blockThirdParty(page); });

test("a stocktake is counted, completed and approved with its adjustments applied", async ({ request }) => {
  const staff = await StaffApi.open(request);
  await staff.installModules("stocktake");
  const id = staff.makerspaceId;
  const products = rowsOf(await staff.get<Page<Product>>(`/admin/makerspace/${id}/inventory?archived=false&q=${encodeURIComponent(SEED.product)}`));
  const drill = products.find((row) => row.name === SEED.product);
  expect(drill, "the seeded product exists").toBeTruthy();

  const session = await staff.post<Stocktake>(`/admin/makerspace/${id}/stocktakes`, { blind: false, notes: "E2E count" });
  expect(session.status).toBe("counting");

  await test.step("a count line is recorded for the drill", async () => {
    await staff.post(`/admin/stocktakes/${session.id}/count-lines`, { product_id: drill!.id, counted_quantity: 4, condition: "available" });
    const detail = await staff.get<Stocktake>(`/admin/stocktakes/${session.id}`);
    expect(detail.status).toBe("counting");
  });

  await test.step("a line must name exactly one of product or asset", async () => {
    const refused = await staff.call("POST", `/admin/stocktakes/${session.id}/count-lines`, { counted_quantity: 1 }, false);
    expect(refused.status).toBe(400);
  });

  await test.step("completing locks the count for review", async () => {
    const completed = await staff.post<Stocktake>(`/admin/stocktakes/${session.id}/complete`, {});
    expect(completed.status).toBe("completed");
    const late = await staff.call("POST", `/admin/stocktakes/${session.id}/count-lines`, { product_id: drill!.id, counted_quantity: 2 }, false);
    expect(late.status, "a completed count takes no more lines").toBeGreaterThanOrEqual(400);
  });

  await test.step("approval then applying the adjustments", async () => {
    const approve = await staff.call<Stocktake>("POST", `/admin/stocktakes/${session.id}/approve`, {}, false);
    if (approve.status === 200) {
      expect(approve.body.status).toBe("approved");
      const applied = await staff.post<Stocktake>(`/admin/stocktakes/${session.id}/apply-adjustments`, {});
      expect(applied.status).toBe("applied");
    } else {
      expect([400, 403, 409]).toContain(approve.status);
      const still = await staff.get<Stocktake>(`/admin/stocktakes/${session.id}`);
      expect(still.status).toBe("completed");
    }
  });
});
