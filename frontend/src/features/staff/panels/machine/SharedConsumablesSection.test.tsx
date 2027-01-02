import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { PrinterPool } from "../../../../generated/api";
import { ConsumablePoolList } from "./SharedConsumablesSection";
import { AlreadySavedError, NetworkError } from "../../../../lib/api/errors";
import { activatePseudoLocale } from "../../../../test/pseudoLocale";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

function pool(id: number, material: string, remaining: string, threshold: string | null, isPublic = true): PrinterPool {
  return {
    id,
    machine_id: null,
    machine_type_id: null,
    material,
    color: "Signal red",
    brand: "Maker",
    unit: "grams",
    initial_grams: "100",
    remaining_grams: remaining,
    low_threshold_grams: threshold,
    is_active: true,
    is_public: isPublic,
    created_at: "",
    updated_at: "",
  };
}

function renderList(pools: PrinterPool[], client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return render(
    <QueryClientProvider client={client}>
      <ConsumablePoolList makerspaceId={1} pools={pools} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockResolvedValue({});
});

describe("ConsumablePoolList", () => {
  it("offers the consumable pool price override only while charges.pricing is on", async () => {
    const path = "/admin/makerspace/1/pricing/overrides/consumable_pool/4";
    staffRequest.mockResolvedValue({ currency: "inr", editable: false, components: [
      { component: "material", label: "Material fee", mode: "inherit", amount: null, cap: null, has_cap: false, default_amount: "2.00", effective_amount: "2.00", effective_source: "default", unit: "material_unit" },
    ] });
    const showPricing = (on: boolean) => {
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
      client.setQueryData(["staff", "makerspaces"], [{ id: 1, enabled_modules: ["machines", "machine_service"],
        enabled_features: ["charges.enabled", "charges.machines", ...(on ? ["charges.pricing"] : [])] }]);
      return renderList([pool(4, "Private PLA", "50", "10", false)], client);
    };
    const off = showPricing(false);
    expect(screen.getByRole("button", { name: "Adjust stock" })).toBeVisible();
    expect(screen.queryByText("Price", { selector: "summary" })).toBeNull();
    expect(staffRequest).not.toHaveBeenCalledWith(path);
    off.unmount();

    showPricing(true);
    expect(await screen.findByText("Price", { selector: "summary" })).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith(path);
  });

  it("shows danger, warning and success stock bands with proportions and labelled colours", () => {
    renderList([
      pool(1, "Empty PLA", "0", "10"),
      pool(2, "Low PETG", "10", "10"),
      pool(3, "Healthy ABS", "75", "10"),
    ]);

    expect(screen.getByText("Empty").parentElement).toHaveClass("bg-danger");
    expect(screen.getByText("Low stock").parentElement).toHaveClass("bg-warn");
    expect(screen.getByText("In stock").parentElement).toHaveClass("bg-success");
    expect(screen.getByRole("progressbar", { name: "Maker Healthy ABS Signal red remaining" })).toHaveAttribute("aria-valuenow", "75");
    expect(screen.getAllByText("Colour: Signal red")).toHaveLength(3);
    expect(screen.getByText("75", { selector: "strong" }).parentElement).toHaveTextContent("75 / 100 grams");
  });

  it("patches requester visibility and adjusts stock through an inline form", async () => {
    renderList([pool(4, "Private PLA", "50", "10", false)]);

    expect(screen.getByText("Hidden from requesters")).toBeVisible();
    // The accessible name leads with the visible text ("Hidden") so voice control can act on what
    // the user reads -- WCAG 2.5.3 Label in Name. Asserting on it here is what keeps that true.
    fireEvent.click(screen.getByRole("button", { name: "Hidden: Maker Private PLA Signal red — activate to show to requesters" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/machine-service/consumable-pools/4",
      expect.objectContaining({ method: "PATCH", body: JSON.stringify({ is_public: true }) }),
    ));

    fireEvent.click(screen.getByRole("button", { name: "Adjust stock" }));
    fireEvent.change(screen.getByLabelText("Adjustment (grams, + or −)"), { target: { value: "-12.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save adjustment" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/machine-service/consumable-pools/4/adjustments",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ quantity_delta: "-12.5", reason: "Manual correction" }) }),
    ));
  });
});

it("stock-once L2: a correction whose answer was lost keeps its key when it is entered again", async () => {
  staffRequest.mockRejectedValue(new NetworkError());
  const enter = async (value: string, count: number) => {
    fireEvent.click(screen.getByRole("button", { name: "Adjust stock" }));
    fireEvent.change(screen.getByLabelText("Adjustment (grams, + or −)"), { target: { value } });
    fireEvent.click(screen.getByRole("button", { name: "Save adjustment" }));
    await waitFor(() => expect(posts()).toHaveLength(count));
  };
  const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST").map(([, init]) => init.headers["Idempotency-Key"]);
  const view = renderList([pool(41, "Private PLA", "50", "10", false)]);
  await enter("-12.5", 1);
  await waitFor(() => expect(screen.getByRole("button", { name: "Cancel" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await enter("-12.5", 2);
  view.unmount();
  staffRequest.mockResolvedValue({});
  renderList([pool(41, "Private PLA", "50", "10", false)]);
  await enter("-12.5", 3);
  await waitFor(() => expect(screen.queryByRole("button", { name: "Save adjustment" })).toBeNull());
  await enter("-12.5", 4);
  const [first, second, third, fourth] = posts();
  expect(first).toMatch(/^[0-9a-f-]{36}$/);
  expect([second, third]).toEqual([first, first]);
  expect(fourth).not.toBe(first);
  // r2 F1: the answer to a repeat keeps the amount and says that nothing was booked; the next press is a new correction.
  await waitFor(() => expect(screen.queryByRole("button", { name: "Save adjustment" })).toBeNull());
  staffRequest.mockRejectedValue(new AlreadySavedError("2026-12-21T09:30:00Z"));
  await enter("-12.5", 5);
  expect(await screen.findByText(/already saved on .* Nothing was booked now/)).toBeInTheDocument();
  expect(screen.getByLabelText("Adjustment (grams, + or −)")).toHaveValue(-12.5);
  fireEvent.click(screen.getByRole("button", { name: "Save adjustment" }));
  await waitFor(() => expect(posts()).toHaveLength(6));
  expect(posts()[5]).not.toBe(posts()[4]);
});

it("r2 F8: the stock correction reason is stored as the fixed English value whatever language staff use", async () => {
  const deactivate = activatePseudoLocale(["Manual correction"]);
  try {
    renderList([pool(4, "Private PLA", "50", "10", false)]);
    fireEvent.click(screen.getByRole("button", { name: "Adjust stock" }));
    fireEvent.change(screen.getByLabelText("Adjustment (grams, + or −)"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save adjustment" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machine-service/consumable-pools/4/adjustments",
      expect.objectContaining({ body: JSON.stringify({ quantity_delta: "5", reason: "Manual correction" }) })));
  } finally { deactivate(); }
});
