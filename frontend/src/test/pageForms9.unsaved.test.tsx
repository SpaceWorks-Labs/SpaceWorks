import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { OffsiteDestinationForm } from "../features/staff/platformConsole/offsite/OffsiteDestinationForm";
import { BulkLimitsApply } from "../features/staff/platformSpaces/BulkLimitsApply";
import { DiscountEditor } from "../features/staff/pricing/DiscountEditor";
import { hasUnsavedWork } from "../lib/unsavedWork";
import { mountForm, provesUnsaved, type UnsavedCase } from "./unsavedCases";

// leave-guard-r3 F3, last group: the two platform forms that still lost typed text without a question.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request }));
beforeEach(() => { request.mockReset().mockResolvedValue({ limits: [], areas: [] }); });

const destination = { id: 3, name: "r2-offsite", endpoint_url: "", bucket: "copies", region: "", prefix: "", addressing_style: "auto", retention_days: 90, enabled: true } as never;
const cases: UnsavedCase[] = [
  ["a discount", <DiscountEditor makerspaceId={7} rule={null} currency="usd" domains={[]} membershipOn={false} onDone={vi.fn()} />, /^Name/],
  ["a new offsite destination", <OffsiteDestinationForm onDone={vi.fn()} />, "Bucket"],
  ["an edited offsite destination", <OffsiteDestinationForm destination={destination} onDone={vi.fn()} />, "Bucket"],
  ["limits for several spaces", <BulkLimitsApply spaces={[{ id: 1, name: "Lab" }]} />, "New value 1", { open: ["Set limits on several spaces"], typed: "5" }],
];
it.each(cases)("%s: untouched holds nothing, typed text does, put back it does not", async (...one) => { await provesUnsaved(one); });

it("a saved destination holds nothing, a refused one still does", async () => {
  const done = vi.fn();
  mountForm(<OffsiteDestinationForm destination={destination} onDone={done} />);
  fireEvent.change(screen.getByLabelText("Bucket"), { target: { value: "copies-2" } });
  request.mockRejectedValueOnce(new Error("Refused"));
  fireEvent.click(screen.getByRole("button", { name: "Save destination" }));
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save destination" }));
  await vi.waitFor(() => expect(done).toHaveBeenCalled());
  expect(hasUnsavedWork()).toBe(false);
});
