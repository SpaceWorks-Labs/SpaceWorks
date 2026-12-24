/** line-web-04a-r2 F2: after a failed upload, Send again uploads only the file that is still missing. */
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { FormEvent, ReactNode } from "react";
import { expect, it, vi } from "vitest";
import type { FormState } from "./PublicPrintRequestForm";
import { PublicPrintRequestPage } from "./PublicPrintRequestPage";

const api = vi.hoisted(() => ({ fetchPrintQueues: vi.fn(), fetchPublicConsumablePools: vi.fn(), fetchPrintStatus: vi.fn(), presignPrintUpload: vi.fn(), submitPrintRequest: vi.fn(), uploadToStorage: vi.fn() }));
vi.mock("./publicApi", () => api);
vi.mock("../../lib/tenant", () => ({ useTenant: () => ({ mode: "single", slug: "lab", modules: new Set(["machine_service"]), bootstrap: { makerspace: { slug: "lab", name: "Lab" }, modules: ["machine_service"], features: ["machines.job_requests"], branding: {} } }), useTenantPath: () => (path = "") => `/m/lab/${path}` }));
vi.mock("../inventory/machineIntakeAvailability", () => ({ machineIntakeAvailable: () => true }));
vi.mock("../../lib/useTenantBranding", () => ({ useTenantBranding: () => ({}) }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({}) }));
vi.mock("../../lib/publicHome", () => ({ publicFamilies: () => [] }));
vi.mock("../../components/layouts", () => ({ PublicLayout: ({ children }: { children: ReactNode }) => <>{children}</>, PublicDetailLayout: ({ sections }: { sections: { content: ReactNode }[] }) => <>{sections.map((section, index) => <div key={index}>{section.content}</div>)}</> }));
vi.mock("./PublicPrintRequestPanels", () => ({ PrintStatusPanel: () => null }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
const files = ["a.stl", "b.stl", "c.stl"].map(name => new File(["solid"], name));
vi.mock("./PublicPrintRequestForm", async original => ({ ...(await original<object>()),
  PrintDetailsForm: ({ form, updateField, setModelFiles, onSubmit, submitPending }: { form: FormState; updateField: (key: "title", value: string) => void;
    setModelFiles: (files: File[]) => void; onSubmit: (event: FormEvent<HTMLFormElement>) => void; submitPending: boolean }) => <form onSubmit={onSubmit}>
    <input aria-label="Title" value={form.title} onChange={event => updateField("title", event.target.value)} />
    <button type="button" onClick={() => setModelFiles(files)}>Add models</button>
    <button type="submit" disabled={submitPending}>Send</button>
  </form> }));

it("re-uploads only the failed file on retry", async () => {
  api.fetchPrintQueues.mockResolvedValue([{ id: 8, machine_type_id: 3 }]);
  api.fetchPublicConsumablePools.mockResolvedValue([]);
  api.fetchPrintStatus.mockResolvedValue({ status: "pending" });
  let id = 40;
  api.presignPrintUpload.mockImplementation(async () => ({ file_id: ++id, upload: { url: "https://storage.test/u", fields: {} } }));
  let failA = true;
  api.uploadToStorage.mockImplementation(async (_upload: unknown, file: File) => {
    if (file.name === "a.stl" && failA) { failA = false; throw new Error("storage refused"); }
  });
  api.submitPrintRequest.mockResolvedValue({ public_token: "tok", status: "pending" });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><PublicPrintRequestPage /></QueryClientProvider></MemoryRouter>);
  fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "Bracket" } });
  fireEvent.click(screen.getByRole("button", { name: "Add models" }));
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Send" })).toBeEnabled());
  await waitFor(() => expect(api.presignPrintUpload).toHaveBeenCalledTimes(3));
  expect(api.submitPrintRequest).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(api.submitPrintRequest).toHaveBeenCalledTimes(1));
  expect(api.presignPrintUpload.mock.calls.slice(3).map(([, body]) => (body as { filename: string }).filename)).toEqual(["a.stl"]);
});
