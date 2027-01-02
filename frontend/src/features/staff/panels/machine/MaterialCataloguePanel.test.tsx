import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MaterialCataloguePanel } from "./MaterialCataloguePanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(), staffRequest }));

it("edits the member questions with the field editor, never raw JSON, and only once they loaded (screens-02b F15)", async () => {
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
  expect(screen.queryByRole("button", { name: /^Save intake/ })).toBeNull();
  await waitFor(() => expect(release).toBeTypeOf("function"));
  release({ intake_schema: schema });
  expect(await screen.findByLabelText("Label")).toHaveValue("Size");
  expect(screen.getByRole("button", { name: "Add a field" })).toBeVisible();
  expect(screen.queryByRole("textbox", { name: "Intake schema" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Save intake fields" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(endpoint, expect.objectContaining({ method: "PUT" })));
  const sent = JSON.parse(staffRequest.mock.calls.find(([, init]) => init?.method === "PUT")![1].body);
  expect(sent).toEqual({ intake_schema: { version: 1, fields: [{ key: "size", label: "Size", type: "text", required: false }] } });
});
