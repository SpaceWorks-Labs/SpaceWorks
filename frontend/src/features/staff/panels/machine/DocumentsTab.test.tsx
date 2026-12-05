import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { DocumentsTab } from "./DocumentsTab";

const { getDocs, removeDoc } = vi.hoisted(() => ({ getDocs: vi.fn(), removeDoc: vi.fn() }));
vi.mock("../../machinesApi", async original => ({ ...(await original<object>()), getMachineDocuments: getDocs, deleteMachineDocument: removeDoc }));

beforeEach(() => {
  getDocs.mockReset(); removeDoc.mockReset();
  getDocs.mockResolvedValue([{ id: 5, original_filename: "manual.pdf", doc_type: "manual", size_bytes: 2048 }]);
  removeDoc.mockResolvedValue(undefined);
});

it("asks before permanently deleting a machine document (UX-PRO K3)", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><DocumentsTab machineId={7} canEdit /></QueryClientProvider>);
  await screen.findByText("manual.pdf");
  fireEvent.click(screen.getByRole("button", { name: /actions|more/i }));
  fireEvent.click(await screen.findByRole("menuitem", { name: /^Delete…/ }));
  const dialog = screen.getByRole("dialog", { name: "Delete manual.pdf?" });
  expect(dialog).toHaveAccessibleDescription(/removed from this machine for good/);
  expect(removeDoc).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Delete document" }));
  await waitFor(() => expect(removeDoc).toHaveBeenCalled());
  expect(removeDoc.mock.calls[0][0]).toBe(5);
});
