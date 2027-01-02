import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuditLog } from "./AuditLog";
import { auditFilterParams, emptyAuditFilters } from "./AuditLogFilters";
import { verificationVerdict, type VerificationRun } from "./AuditVerificationStatus";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return { ...actual, staffRequest };
});

const page = {
  count: 1,
  next: null,
  previous: null,
  results: [
    {
      id: 5, actor: 2, action: "request.issued", action_label: "Request issued", actor_display: "Jo",
      makerspace: 7, target_type: "hardware_requests.hardwarerequest", target_id: "9",
      meta: { box_id: 4 }, meta_redacted: true, created_at: "2026-10-01T10:00:00Z", target_link: null,
    },
  ],
};

const coverage = {
  attempt: 1, chain_status: "locally_verified", anchor_status: "externally_anchored",
  row_count: 2, mac_valid_count: 2, unattested_count: 0, mac_invalid_count: 0,
  mac_unavailable_count: 0, unbatched_count: 0, local_batch_verified_count: 2,
  batch_invalid_count: 0, batch_unavailable_count: 0, externally_anchored_count: 2,
};

function run(overrides: Partial<VerificationRun> = {}, cov: Partial<typeof coverage> = {}): VerificationRun {
  return { id: 1, state: "SUCCEEDED", terminal: true, coverage: { ...coverage, ...cov }, ...overrides };
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <MemoryRouter><QueryClientProvider client={client}>
      <AuditLog />
    </QueryClientProvider></MemoryRouter>,
  );
}

function setFilter(label: string, value: string) {
  const trigger = screen.queryByRole("button", { name: /^Filters/ });
  if (trigger) fireEvent.click(trigger);
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const close = screen.queryByRole("button", { name: "Show results" });
  if (close) fireEvent.click(close);
}

describe("AuditLog", () => {
  beforeEach(() => {
    staffRequest.mockReset();
    staffRequest.mockImplementation((path: string, options?: RequestInit) => {
      if (options?.method === "POST") return Promise.resolve({ id: 1, state: "QUEUED", deduplicated: false, status_url: "/api/v1/admin/makerspace/7/audit-verifications/1" });
      if (path.includes("/audit-verifications/1")) return Promise.resolve(run());
      return Promise.resolve(page);
    });
  });

  it("renders the label and only the projected metadata", async () => {
    renderPanel();
    expect(await screen.findByText("Request issued")).toBeTruthy();
    fireEvent.click(screen.getByText("View details"));
    const details = document.getElementById(screen.getByRole("button", { name: "Hide details" }).getAttribute("aria-controls")!);
    expect(within(details!).getByText("Request issued")).toBeInTheDocument();
    expect(within(details!).getByText("request.issued", { selector: "code" })).toBeInTheDocument();
    expect(screen.getByText(/box_id: 4/)).toBeTruthy();
    expect(screen.getByText(/some details withheld/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hide details" }));
    expect(screen.queryByText(/box_id: 4/)).toBeNull();
  });

  it("resets to page 1 and sends validated filter names on change", async () => {
    staffRequest.mockImplementation((path: string) => Promise.resolve({ ...page, count: 48,
      next: path.includes("page=2") ? null : "?page=2", previous: path.includes("page=2") ? "?page=1" : null }));
    renderPanel();
    await screen.findByText("Request issued");
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(staffRequest.mock.calls[staffRequest.mock.calls.length - 1]?.[0]).toContain("page=2"));
    setFilter("Action", "request.issued");
    await waitFor(() => {
      const calls = staffRequest.mock.calls; const last = calls[calls.length - 1]?.[0] as string;
      expect(last).toContain("action=request.issued");
      expect(last).toContain("page=1");
    });
  });

  it("requires a makerspace before verifying, then posts the filters without it", async () => {
    renderPanel();
    const button = await screen.findByRole("button", { name: "Verify these entries" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    setFilter("Makerspace ID", "7");
    setFilter("Action", "x.y");
    fireEvent.click(screen.getByRole("button", { name: "Verify these entries" }));
    await screen.findByText("All entries fully verified.");
    const post = staffRequest.mock.calls.find(([, options]) => options?.method === "POST");
    expect(post?.[0]).toBe("/admin/makerspace/7/audit-verifications");
    expect(JSON.parse(post?.[1]?.body as string)).toEqual({ action: "x.y" });
  });

  it("clears the old verdict on a filter or makerspace change without polling the old run in another tenant", async () => {
    renderPanel();
    setFilter("Makerspace ID", "7");
    fireEvent.click(screen.getByRole("button", { name: "Verify these entries" }));
    await screen.findByText("All entries fully verified.");
    setFilter("Action", "request.returned");
    expect(screen.queryByText("All entries fully verified.")).toBeNull();
    setFilter("Makerspace ID", "8");
    await waitFor(() => expect(staffRequest.mock.calls[staffRequest.mock.calls.length - 1]?.[0]).toContain("makerspace=8"));
    expect(staffRequest.mock.calls.some(([path]) => path === "/admin/makerspace/8/audit-verifications/1")).toBe(false);
    expect(screen.getByRole("button", { name: "Verify these entries" })).toBeEnabled();
  });

  it("renders audit request errors", async () => {
    staffRequest.mockRejectedValue(new Error("Invalid audit range."));
    renderPanel();
    // Restored: the server's reason is shown, as the pre-revamp log did.
    expect(await screen.findByText("Couldn't load audit entries (Invalid audit range.). Try again.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  });
});

describe("verificationVerdict", () => {
  it("never claims full verification without every dimension", () => {
    expect(verificationVerdict(run())).toBe("verified");
    expect(verificationVerdict(run({}, { anchor_status: "not_configured", externally_anchored_count: 0 })))
      .toBe("partial");
    expect(verificationVerdict(run({}, { unbatched_count: 1, local_batch_verified_count: 1 })))
      .toBe("partial");
    expect(verificationVerdict(run({}, { mac_invalid_count: 1 }))).toBe("problems");
    expect(verificationVerdict(run({ state: "RUNNING", terminal: false }))).toBe("in_progress");
    expect(verificationVerdict(run({ state: "TIMED_OUT" }))).toBe("did_not_complete");
  });
});

describe("auditFilterParams", () => {
  it("maps local dates to an inclusive start and exclusive next-day end", () => {
    const params = auditFilterParams({ ...emptyAuditFilters, start: "2026-10-01", end: "2026-10-01" });
    expect(new Date(params.end).getTime() - new Date(params.start).getTime()).toBe(24 * 3600 * 1000);
  });
});

describe("audit filters inside one space (UX-B 1.0.0)", () => {
  // Decision 2263f: people know a name, not an account number.
  it("filters the list by a person's name and leaves the name out of a verification", async () => {
    staffRequest.mockImplementation(async (path: string) => path.includes("audit-verifications") ? { results: [] } : page);
    renderPanel();
    await screen.findByText("Request issued");
    setFilter("Person's name", "Ana Silva");
    await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("/admin/audit-logs?person=Ana+Silva"))).toBe(true));
    expect(await screen.findByRole("button", { name: /Person's name: Ana Silva/ })).toBeVisible();
    expect(staffRequest.mock.calls.filter(([path]) => String(path).includes("audit-verifications")).some(([path, init]) =>
      /person/.test(String(path) + String((init as RequestInit | undefined)?.body ?? "")))).toBe(false);
  });

  it("does not offer a Makerspace ID filter that could only refuse", async () => {
    staffRequest.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
    render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuditLog makerspaceId={7} actions={["view_audit"]} /></QueryClientProvider></MemoryRouter>);
    await waitFor(() => expect(staffRequest).toHaveBeenCalled());
    expect(screen.queryByLabelText("Makerspace ID")).toBeNull();
  });
});

it("says that the audit checks could not be loaded, and still shows the entries", async () => {
  staffRequest.mockReset().mockImplementation((path: string) => path.includes("audit-verification")
    ? Promise.reject(new Error("offline")) : Promise.resolve(page));
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AuditLog makerspaceId={7} actions={["view_audit", "manage_makerspace"]} /></QueryClientProvider></MemoryRouter>);
  expect(await screen.findByText(/Couldn't load the audit checks/)).toBeVisible();
  expect(await screen.findByText("Request issued")).toBeVisible();
});

it("names an entry a move brought without its name apart from the system's own (2445)", async () => {
  const row = page.results[0];
  staffRequest.mockReset();
  staffRequest.mockResolvedValue({ ...page, count: 3, results: [
    { ...row, id: 6, action_label: "Imported entry", actor_display: null, actor_not_carried: true },
    { ...row, id: 7, action_label: "System entry", actor_display: null, actor_not_carried: false },
    { ...row, id: 8, action_label: "Own entry" },
  ] });
  renderPanel();
  for (const [label, actor] of [["Imported entry", "Name not carried over by the move"], ["System entry", "System"], ["Own entry", "Jo"]]) {
    const cell = (await screen.findAllByText(label))[0].parentElement!;
    expect(within(cell).getByText(actor, { exact: true })).toBeInTheDocument();
  }
});
