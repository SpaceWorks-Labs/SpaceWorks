import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { EquipmentKitManager } from "./EquipmentKitManager";

// The detail read always rejects; `api.status` picks the HTTP status for each test.
const api = vi.hoisted(() => ({ status: 500 }));
vi.mock("../inventory/useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "1" }) }));
vi.mock("../../lib/api/sessionTokens", () => ({ getSessionOwner: () => "1" }));
vi.mock("./StaffListContext", async () => { const React = await import("react"); return { StaffListContext: React.createContext({ actorId: 1 }) }; });
vi.mock("./KitProductPicker", () => ({ KitProductPicker: () => null }));
vi.mock("../inventory/equipmentKitsApi", () => ({
  staffKits: async () => ({ count: 1, next: null, previous: null, results: [{ id: 3, name: "Kit", revision: 1, current_version: 1, published_for_contexts: true, archived: false }] }),
  staffKit: () => Promise.reject(Object.assign(new Error("kit read failed"), { status: api.status })), createKitVersion: vi.fn(), archiveKit: vi.fn(), createKit: vi.fn(), publishKit: vi.fn(),
}));
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <EquipmentKitManager tenant={4} canEdit /></QueryClientProvider>);
beforeEach(() => { api.status = 500; });

it("P5-F7: a 500 on the kit detail keeps the editor and offers Retry, not 'unavailable for your access'", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "View" }));
  expect(await screen.findByText("This kit could not be loaded.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save kit" })).toBeInTheDocument();
  expect(screen.queryByText("Kits are unavailable for your access.")).toBeNull();
});

it("P5-F7: a 403 still hides the manager as an access refusal", async () => {
  api.status = 403;
  show();
  fireEvent.click(await screen.findByRole("button", { name: "View" }));
  expect(await screen.findByText("Kits are unavailable for your access.")).toBeInTheDocument();
});

it("screens-01a F22: View asks before it replaces a kit that is being typed", async () => {
  show();
  fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "My new kit" } });
  fireEvent.click(await screen.findByRole("button", { name: "View" }));
  expect(screen.getByRole("dialog", { name: "Discard the kit you are editing?" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  expect(screen.getByLabelText("Name")).toHaveValue("My new kit");
});
