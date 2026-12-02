import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { HardwareMoveForm, type HardwareForm } from "./ProcurementMoveForms";

// UX-B 1.0.0 open P2: moving a bought item into inventory uses the item editor's Show-count rule
// (InventoryItemFields): Show count works only for a public item in Exact count mode, and a hidden count is warned.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<object>("../../../lib/api")), staffRequest: request }));

const start: HardwareForm = { mode: "create", quantity: "1", productId: "", name: "Multimeter", description: "", category: "", box: "",
  trackingMode: "quantity", isPublic: true, publicAvailabilityMode: "status_only", showPublicCount: false, publicSelfCheckoutEnabled: false };
let latest: HardwareForm = start;

function Harness({ initial = start }: { initial?: HardwareForm }) {
  const [form, setForm] = useState(initial);
  latest = form;
  return <HardwareMoveForm form={form} setForm={setForm} makerspaceId={1} categories={[]} />;
}

function setup(initial?: HardwareForm) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Harness initial={initial} /></QueryClientProvider>);
}

const showCount = () => screen.getByRole("checkbox", { name: "Show count" });

beforeEach(() => { request.mockReset(); request.mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); latest = start; });

describe("procurement move: public count gate", () => {
  it("keeps Show count off-limits until a public item is set to Exact count, and explains why", () => {
    setup();
    expect(showCount()).toBeDisabled();
    expect(showCount()).toHaveAccessibleDescription("Show count applies only to a public item set to Exact count.");
    fireEvent.change(screen.getByLabelText("Visibility"), { target: { value: "exact_count" } });
    expect(showCount()).toBeEnabled();
  });

  it("warns that the count is hidden until Show count is on, then confirms members see it", () => {
    setup();
    fireEvent.change(screen.getByLabelText("Visibility"), { target: { value: "exact_count" } });
    expect(showCount()).toHaveAccessibleDescription("Count hidden: members see only a status (Available, Limited or Unavailable) until Show count is on.");
    fireEvent.click(showCount());
    expect(latest.showPublicCount).toBe(true);
    expect(showCount()).toHaveAccessibleDescription("Members see the exact number available.");
  });

  it("closes the gate again when the item stops being public", () => {
    setup({ ...start, publicAvailabilityMode: "exact_count", showPublicCount: true });
    expect(showCount()).toBeEnabled();
    fireEvent.click(screen.getByRole("checkbox", { name: "Public" }));
    expect(showCount()).toBeDisabled();
    expect(screen.getByText("Show count applies only to a public item set to Exact count.")).toBeVisible();
  });
});
