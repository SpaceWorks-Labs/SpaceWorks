import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { PublicMachinesPage } from "./PublicMachinesPage";
import { tenantPublicRequest } from "../../lib/api";

vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), tenantPublicRequest: vi.fn(), StructuredApiError: class extends Error {} }));
const flags = vi.hoisted(() => ({ modules: ["machines"], features: ["machines.public_detail"] }));
vi.mock("../../lib/tenant", () => ({
  useTenant: () => ({ mode: "single", slug: "lab", bootstrap: {
    ...flags, makerspace: { name: "Lab", slug: "lab" }, branding: {},
  } }),
  useOptionalTenant: () => null,
  useTenantPath: () => (part = "") => part ? `/m/lab/${part}` : "/m/lab",
}));
vi.mock("../../lib/useTenantBranding", () => ({ useTenantBranding: () => ({}) }));
vi.mock("./usePublicInventory", () => ({ useTenantBootstrap: () => ({}) }));

beforeEach(() => { flags.modules = ["machines"]; flags.features = ["machines.public_detail"]; });

it.each(["type link", "structured intake button"] as const)("shows the per-machine Request a job %s only with machine_service on", async entryKind => {
  flags.modules = ["machines", "membership", "presence"];
  flags.features.push("machines.job_requests");
  const structured = entryKind === "structured intake button";
  if (structured) flags.features.push("machines.structured_intake");
  const request = vi.mocked(tenantPublicRequest);
  request.mockReset();
  request.mockImplementation(async (_slug, path) => {
    if (path.endsWith("/machine-jobs/types")) return structured ? [] : [{ machine_type_id: 4 }];
    if (path.endsWith("/intake")) return { intake_schema: { version: 1, fields: [] } };
    return { count: 1, results: [{ id: 1, name: "Laser cutter", machine_type: { id: 4, name: "Laser", icon: "" }, status: "idle", image_url: null, usage_hours: "0" }] };
  });
  const show = () => render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><PublicMachinesPage /></QueryClientProvider></MemoryRouter>);
  const entry = () => structured ? screen.queryByRole("button", { name: "Request a job" }) : screen.queryAllByRole("link", { name: "Request a job" })
    .find(link => link.getAttribute("href") === "/m/lab/machine-jobs/new?type=4") ?? null;
  const off = show();
  await screen.findByText("Laser cutter");
  expect(entry()).toBeNull();
  expect(request).not.toHaveBeenCalledWith("lab", "/public/lab/machine-jobs/types");
  off.unmount();

  flags.modules.push("machine_service");
  show();
  await waitFor(() => expect(entry()).toBeVisible());
});

it("loads subsequent machine pages through the tenant transport", async () => {
  const request = vi.mocked(tenantPublicRequest);
  request.mockImplementation(async (_slug, path) => ({
    count: 25, next: path.includes("page=1") ? "https://untrusted.example/page2" : null, previous: null,
    results: [{ id: 1, name: path.includes("page=2") ? "Second page laser" : "First page laser",
      machine_type: { id: 4, name: "Laser", icon: "" }, status: "idle", image_url: null, usage_hours: "0.00",
      queue: path.includes("page=2")
        ? { length: 3, eta_minutes: 65, estimated_clear_at: "2026-10-18T11:05:00Z", calculated_at: "2026-10-18T10:00:00Z", confidence: "estimated", reasons: [] }
        : { length: 2, eta_minutes: null, estimated_clear_at: null, calculated_at: "2026-10-18T10:00:00Z", confidence: "unavailable", reasons: ["missing_estimate"] } }],
  }));
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PublicMachinesPage />
  </QueryClientProvider></MemoryRouter>);
  await screen.findByText("First page laser");
  // Unknown work never reads as zero: the server's unavailable summary stays unavailable.
  expect(screen.getByText("Clear time unavailable")).toBeInTheDocument();
  expect(screen.getByText("2 jobs in line")).toBeInTheDocument();
  expect(screen.queryByText(/processing hours/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await screen.findByText("Second page laser");
  expect(screen.getByText(/Estimated queue clears in about 1 h 5 min/)).toBeInTheDocument();
  expect(document.querySelector("time[datetime='2026-10-18T11:05:00Z']")).not.toBeNull();
  await waitFor(() => expect(request).toHaveBeenCalledWith("lab", "/public/lab/machines/details?page=2&page_size=24"));
  expect(request.mock.calls.every(call => call[1].startsWith("/public/lab/"))).toBe(true);
});

it("sends kind and training filters to the server, which filters before paging, and keeps them in the URL", async () => {
  const request = vi.mocked(tenantPublicRequest); request.mockReset();
  const laser = { id: 1, name: "Laser cutter", machine_type: { id: 1, name: "Laser", icon: "" }, status: "idle", image_url: null, usage_hours: "2", training_required: true };
  const drill = { id: 2, name: "Drill press", machine_type: { id: 2, name: "Drill", icon: "" }, status: "idle", image_url: null, usage_hours: "4", training_required: false };
  // Page 1 holds only lasers; the server's kinds list still names the drill that sits on page 2.
  request.mockImplementation(async (_slug, path) => ({ count: path.includes("kind=Drill") ? 1 : 30, next: null, previous: null,
    kinds: [{ name: "Drill", icon: "" }, { name: "Laser", icon: "" }],
    results: path.includes("kind=Drill") ? [drill] : [laser] }));
  let location = "";
  const Spy = () => { location = useLocation().search; return null; };
  render(<MemoryRouter initialEntries={["/machines?training_required=true"]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PublicMachinesPage /><Spy />
  </QueryClientProvider></MemoryRouter>);
  await screen.findByText("Laser cutter");
  expect(screen.getByText("Access needed: ask the space")).toBeVisible();
  await waitFor(() => expect(request).toHaveBeenCalledWith("lab", "/public/lab/machines/details?page=1&page_size=24&training_required=true"));
  expect(screen.getByRole("button", { name: "Access needed" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "Access needed" }));
  await waitFor(() => expect(request).toHaveBeenLastCalledWith("lab", "/public/lab/machines/details?page=1&page_size=24"));
  fireEvent.click(await screen.findByRole("button", { name: "Drill" }));
  expect(await screen.findByText("Drill press")).toBeVisible();
  expect(screen.getByText("Open to all members")).toBeVisible();
  expect(screen.queryByText("Laser cutter")).toBeNull();
  expect(request).toHaveBeenLastCalledWith("lab", "/public/lab/machines/details?page=1&page_size=24&kind=Drill");
  expect(location).toBe("?kind=Drill");
  fireEvent.click(screen.getByRole("button", { name: "All kinds" }));
  await screen.findByText("Laser cutter");
  expect(location).toBe("");
});

it("titles the public machines page with the makerspace name", async () => {
  const request = vi.mocked(tenantPublicRequest); request.mockReset();
  request.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PublicMachinesPage /></QueryClientProvider></MemoryRouter>);
  await waitFor(() => expect(document.title).toBe("Machines · Lab"));
});

it("goes from the page title to the machine groups without skipping a heading level (screens-06-r2 F10)", async () => {
  vi.mocked(tenantPublicRequest).mockResolvedValue({ count: 1, next: null, previous: null, results: [
    { id: 1, name: "Laser cutter", machine_type: { id: 4, name: "Laser", icon: "" }, status: "idle", image_url: null, usage_hours: "0" }] });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PublicMachinesPage /></QueryClientProvider></MemoryRouter>);
  await screen.findByText("Laser cutter");
  const levels = screen.getAllByRole("heading").map(heading => Number(heading.tagName.slice(1)));
  levels.forEach((level, index) => expect(level - (levels[index - 1] ?? 0), `heading ${index + 1} of ${levels}`).toBeLessThanOrEqual(1));
});
