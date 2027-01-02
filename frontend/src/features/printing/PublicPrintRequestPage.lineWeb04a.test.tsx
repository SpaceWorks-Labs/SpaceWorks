/** line-web-04a P1-F5: "Send another request" opens an empty form, not the job just sent. */
import { fireEvent, render, screen } from "@testing-library/react";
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
vi.mock("./PublicPrintRequestForm", async original => ({ ...(await original<object>()),
  PrintDetailsForm: ({ form, updateField, modelFiles, setModelFiles, onSubmit }: { form: FormState; updateField: (key: "title", value: string) => void;
    modelFiles: File[]; setModelFiles: (files: File[]) => void; onSubmit: (event: FormEvent<HTMLFormElement>) => void }) => <form onSubmit={onSubmit}>
    <input aria-label="Title" value={form.title} onChange={event => updateField("title", event.target.value)} />
    <p>{`${modelFiles.length} model files`}</p>
    <button type="button" onClick={() => setModelFiles([new File(["solid"], "bracket.stl")])}>Add model</button>
    <button type="submit">Send</button>
  </form> }));

it("clears the title and files after a request is sent", async () => {
  api.fetchPrintQueues.mockResolvedValue([{ id: 8, machine_type_id: 3 }]);
  api.fetchPublicConsumablePools.mockResolvedValue([]);
  api.fetchPrintStatus.mockResolvedValue({ status: "pending" });
  api.presignPrintUpload.mockResolvedValue({ file_id: 41, upload: { url: "https://storage.test/u", fields: {} } });
  api.uploadToStorage.mockResolvedValue(undefined);
  api.submitPrintRequest.mockResolvedValue({ public_token: "tok", status: "pending" });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PublicPrintRequestPage /></QueryClientProvider></MemoryRouter>);
  fireEvent.change(await screen.findByLabelText("Title"), { target: { value: "Bracket" } });
  fireEvent.click(screen.getByRole("button", { name: "Add model" }));
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  fireEvent.click(await screen.findByRole("button", { name: /Send another request/ }));
  expect(await screen.findByLabelText("Title")).toHaveValue("");
  expect(screen.getByText("0 model files")).toBeInTheDocument();
  expect(api.submitPrintRequest).toHaveBeenCalledTimes(1);
});
