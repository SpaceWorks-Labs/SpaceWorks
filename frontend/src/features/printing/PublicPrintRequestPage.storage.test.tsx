import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { PublicPrintRequestPage } from "./PublicPrintRequestPage";

const availability = vi.hoisted(() => ({ printing: true, jobs: false }));
const api = vi.hoisted(() => ({ fetchPrintQueues: vi.fn(), fetchPublicConsumablePools: vi.fn(), fetchPrintStatus: vi.fn(), presignPrintUpload: vi.fn(), submitPrintRequest: vi.fn(), uploadToStorage: vi.fn() }));
vi.mock("./publicApi", () => api);
vi.mock("../../lib/tenant", () => ({ useTenant: () => ({ mode: "single", slug: "lab", modules: new Set(["membership", "presence", ...(availability.printing ? ["machine_service"] : [])]), bootstrap: { makerspace: { slug: "lab", name: "Lab" }, modules: ["membership", "presence", ...(availability.printing ? ["machine_service"] : [])], features: availability.jobs ? ["machines.job_requests"] : [], branding: {} } }), useTenantPath: () => (path = "") => `/m/lab/${path}` }));
vi.mock("../../lib/useTenantBranding", () => ({ useTenantBranding: () => ({}) }));
vi.mock("../inventory/usePublicInventory", () => ({ useTenantBootstrap: () => ({}) }));
vi.mock("../../lib/publicHome", () => ({ publicFamilies: () => [] }));
vi.mock("../../components/layouts", () => ({ PublicLayout: ({ children }: { children: ReactNode }) => <>{children}</>, PublicDetailLayout: ({ sections, actionCard }: { sections: { content: ReactNode }[]; actionCard: { form: ReactNode } }) => <>{sections.map((section, index) => <div key={index}>{section.content}</div>)}{actionCard.form}</> }));
vi.mock("./PublicPrintRequestPanels", () => ({ PrintStatusPanel: ({ publicToken }: { publicToken?: string }) => <p>Tracking {publicToken}</p> }));
vi.mock("./PublicPrintRequestForm", async original => ({ ...(await original<object>()), PrintDetailsForm: () => <p>New print form</p> }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));

afterEach(() => { vi.restoreAllMocks(); });

// UIUX-AUDIT-1.0.0 (UX-A): with site data blocked, reading the saved status token threw and the page went blank.
it("still opens the print page when the browser blocks site storage", async () => {
  availability.printing = true; availability.jobs = false;
  api.fetchPrintQueues.mockReset(); api.fetchPrintStatus.mockReset(); api.fetchPrintStatus.mockResolvedValue({ status: "pending" });
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new DOMException("blocked", "SecurityError"); });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("blocked", "SecurityError"); });
  window.history.replaceState({}, "", "/m/lab/print?token=private-token");
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PublicPrintRequestPage /></QueryClientProvider></MemoryRouter>);
  expect(await screen.findByText("Tracking private-token")).toBeInTheDocument();
  await waitFor(() => expect(api.fetchPrintStatus).toHaveBeenCalledWith("private-token"));
});
