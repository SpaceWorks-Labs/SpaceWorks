import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MaterialCataloguePanel } from "./MaterialCataloguePanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(), staffRequest }));

it("hydrates the intake schema before allowing Save and keeps the saved fields on an unchanged submit", async () => {
  const schema = { version: 1, fields: [{ key: "size", label: "Size", type: "text" }] };
  const endpoint = "/admin/makerspaces/7/machine-types/3/intake";
  let release!: (value: { intake_schema: unknown }) => void;
  staffRequest.mockImplementation((path, init) => {
    expect(path).toBe(endpoint);
    if (init?.method === "PUT") return Promise.resolve({ intake_schema: schema });
    return new Promise(resolve => { release = resolve; });
  });
  render(<QueryClientProvider client={new QueryClient()}>
    <MaterialCataloguePanel makerspaceId={7} typeId={3} custom materialsEnabled={false} intakeEnabled />
  </QueryClientProvider>);
  expect(screen.getByRole("button", { name: "Save intake schema" })).toBeDisabled();
  await waitFor(() => expect(release).toBeTypeOf("function"));
  release({ intake_schema: schema });
  await waitFor(() => expect(screen.getByRole("textbox", { name: "Intake schema" })).toHaveValue(JSON.stringify(schema, null, 2)));
  fireEvent.click(screen.getByRole("button", { name: "Save intake schema" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(endpoint, {
    method: "PUT", body: JSON.stringify({ intake_schema: schema }),
  }));
});
