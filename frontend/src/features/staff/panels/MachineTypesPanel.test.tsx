import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MachineTypesPanel } from "./MachineTypesPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const customType = {
  id: 4,
  slug: "laser-cutter",
  name: "Laser cutter",
  icon: "",
  is_builtin: false,
  managing_action: "",
  makerspace: 7,
  capability_config: {
    metering_unit: "count",
    requires_booking: false,
    accepted_materials: ["Plywood"],
    accepted_colours: ["Clear"],
  },
};

function renderPanel(canConfigure = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MachineTypesPanel makerspaceId={7} canConfigureMachineTypes={canConfigure} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string) => {
    if (path.endsWith("machine-type-pricing")) return Promise.resolve({ currency: "INR", results: [] });
    if (path.endsWith("machine-types")) return Promise.resolve([customType]);
    return Promise.resolve(customType);
  });
});

describe("MachineTypesPanel capability presets", () => {
  it("discloses the booking limit on custom create and edit controls", async () => {
    renderPanel();
    fireEvent.click(screen.getByText("Machine types and pricing"));
    await screen.findByRole("button", { name: "Save type" });

    expect(screen.getAllByRole("checkbox", { name: "Requires booking" })).toHaveLength(2);
    // screens-02a F5: the rule is live (it blocks a session without a booking), so the text says when.
    expect(screen.getByText(/a member must have a booking to start a session/)).toHaveTextContent("Service requests never need a booking.");
  });

  it("keeps the booking disclosure visible to read-only staff", async () => {
    renderPanel(false);
    fireEvent.click(screen.getByText("Machine types and pricing"));

    const flag = await screen.findByRole("checkbox", { name: "Requires booking" });
    expect(flag).toBeDisabled();
    expect(screen.getByText(/a member must have a booking to start a session/)).toBeVisible();
  });

  it("labels built-in laser and CNC types that need a booking", async () => {
    const builtins = ["laser_cutter", "cnc_router"].map((slug, index) => ({
      ...customType,
      id: index + 1,
      slug,
      name: slug,
      is_builtin: true,
      makerspace: null,
      capability_config: { metering_unit: "minutes", requires_booking: true },
    }));
    staffRequest.mockImplementation((path: string) => {
      if (path.endsWith("machine-types")) return Promise.resolve(builtins);
      return Promise.resolve({ currency: "INR", results: [] });
    });
    renderPanel();
    fireEvent.click(screen.getByText("Machine types and pricing"));

    expect(await screen.findAllByText(/requires booking/)).toHaveLength(2);
    expect(screen.queryByText(/not yet enforced/)).not.toBeInTheDocument();
  });

  it("rejects blank and case-insensitive duplicate entries before creation", async () => {
    renderPanel();
    fireEvent.click(screen.getByText("Machine types and pricing"));
    const createButton = await screen.findByRole("button", { name: "Create type" });
    const createForm = createButton.closest("form");
    expect(createForm).not.toBeNull();
    const form = within(createForm!);

    fireEvent.click(form.getByRole("button", { name: "Add material" }));
    expect(form.getByRole("alert")).toHaveTextContent("Material cannot be blank.");

    fireEvent.change(form.getByRole("textbox", { name: "New material" }), { target: { value: "Acrylic" } });
    fireEvent.click(form.getByRole("button", { name: "Add material" }));
    fireEvent.change(form.getByRole("textbox", { name: "New material" }), { target: { value: "acrylic" } });
    fireEvent.click(form.getByRole("button", { name: "Add material" }));

    expect(form.getByRole("alert")).toHaveTextContent("This material already exists.");
    expect(form.getByRole("button", { name: "Remove material Acrylic" })).toBeVisible();
  });

  it("omits a preset key when the custom type list is emptied", async () => {
    renderPanel();
    fireEvent.click(screen.getByText("Machine types and pricing"));
    const saveButton = await screen.findByRole("button", { name: "Save type" });
    const editForm = saveButton.closest("form");
    expect(editForm).not.toBeNull();
    const form = within(editForm!);

    fireEvent.click(form.getByRole("button", { name: "Remove material Plywood" }));
    fireEvent.click(saveButton);

    await waitFor(() => {
      const updateCall = staffRequest.mock.calls.find(([, options]) => options?.method === "PATCH");
      expect(updateCall).toBeDefined();
      const body = JSON.parse(updateCall![1].body);
      expect(body.capability_config).not.toHaveProperty("accepted_materials");
      expect(body.capability_config.accepted_colours).toEqual(["Clear"]);
    });
  });
});

describe("MachineTypesPanel pricing load (UX-B 1.0.0)", () => {
  it("never offers Save pricing while the stored rate card failed to load, so prices are not overwritten with 0.00", async () => {
    const { apiError } = await import("../../../lib/api/errors");
    staffRequest.mockImplementation((path: string) => {
      if (path.endsWith("machine-type-pricing")) return Promise.reject(apiError(503, {}));
      if (path.endsWith("machine-types")) return Promise.resolve([customType]);
      return Promise.resolve(customType);
    });
    renderPanel();
    fireEvent.click(screen.getByText("Machine types and pricing"));
    expect((await screen.findAllByText("Couldn't load pricing. Try again.")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Save pricing" })).not.toBeInTheDocument();
  });
});

it("lets a rate be cleared and retyped without the old value coming back (screens-02a F22)", async () => {
  staffRequest.mockImplementation((path: string) => Promise.resolve(path.endsWith("machine-type-pricing")
    ? { currency: "INR", results: [{ machine_type_id: 4, rate_per_unit: "25.00", flat_fee: "0.00", payment_enabled: true }] } : path.endsWith("machine-types") ? [customType] : customType));
  renderPanel();
  fireEvent.click(screen.getByText("Machine types and pricing"));
  const rate = await screen.findByLabelText("Rate per unit (INR)");
  await waitFor(() => expect(rate).toHaveValue(25));
  fireEvent.change(rate, { target: { value: "" } });
  expect(rate).toHaveValue(null);
  expect(screen.getByRole("button", { name: "Save pricing" })).toBeDisabled();
});
