import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { DocumentsTab } from "./DocumentsTab";

const { getDocs, removeDoc, getUrl } = vi.hoisted(() => ({ getDocs: vi.fn(), removeDoc: vi.fn(), getUrl: vi.fn() }));
vi.mock("../../machinesApi", async original => ({ ...(await original<object>()), getMachineDocuments: getDocs, deleteMachineDocument: removeDoc, getMachineDocumentUrl: getUrl }));

beforeEach(() => {
  vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://files.example");
  getDocs.mockReset(); removeDoc.mockReset(); getUrl.mockReset();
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

it("offers only supported document types and opens the window before the signed URL arrives", async () => {
  let release!: (value: { url: string }) => void;
  getUrl.mockImplementation(() => new Promise(resolve => { release = resolve; }));
  const replace = vi.fn();
  const tab = { opener: window, location: { replace }, document: document.implementation.createHTMLDocument() } as unknown as Window;
  const open = vi.spyOn(window, "open").mockReturnValue(tab);
  try {
    render(<QueryClientProvider client={new QueryClient()}><DocumentsTab machineId={7} canEdit /></QueryClientProvider>);
    const type = screen.getByRole("combobox", { name: "Document type" });
    expect(within(type).getAllByRole("option").map(option => (option as HTMLOptionElement).value)).toEqual(["manual", "sop"]);
    fireEvent.click(await screen.findByRole("button", { name: "View" }));
    expect(open).toHaveBeenCalledExactlyOnceWith("", "_blank");
    await waitFor(() => expect(getUrl).toHaveBeenCalledExactlyOnceWith(5));
    expect(replace).not.toHaveBeenCalled();
    release({ url: "https://files.example/manual.pdf" });
    await waitFor(() => expect(replace).toHaveBeenCalledExactlyOnceWith("https://files.example/manual.pdf"));
    expect(tab.opener).toBeNull();
  } finally { open.mockRestore(); }
});
