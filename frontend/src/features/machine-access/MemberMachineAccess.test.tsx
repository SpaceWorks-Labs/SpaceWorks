import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { memberRequest } from "../../lib/api";
import { MemberMachineAccess } from "./MemberMachineAccess";

vi.mock("../../lib/api", () => ({ memberRequest: vi.fn(), staffRequest: vi.fn() }));

function show() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemberMachineAccess makerspaceId={3} /></QueryClientProvider>);
}

describe("my machine access", () => {
  it("shows live and ended access plus the machines open to all members", async () => {
    vi.mocked(memberRequest).mockResolvedValue({
      grants: [
        { id: 1, machine_id: null, machine_name: null, machine_type_name: "Laser", granted_at: "2026-11-01T00:00:00Z", expires_at: null, status: "live" },
        { id: 2, machine_id: 9, machine_name: "Mill 1", machine_type_name: null, granted_at: "2026-01-01T00:00:00Z", expires_at: "2026-02-01T00:00:00Z", status: "expired" },
      ],
      open_machines: [{ id: 4, name: "Bench saw" }],
    });
    show();
    expect(await screen.findByText(/Every Laser machine/)).toBeVisible();
    expect(screen.getByText("Mill 1")).toBeVisible();
    expect(screen.getByText("Has access")).toBeVisible();
    expect(screen.getByText("Ended")).toBeVisible();
    expect(screen.getByText("Ask the machine's manager to renew it.", { exact: false })).toBeVisible();
    expect(screen.getByText("Bench saw")).toBeVisible();
    expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/machine-access");
  });

  it("names the space's last day of access, not the reader's (space-clock-r6 F4)", async () => {
    vi.stubEnv("TZ", "UTC");
    vi.mocked(memberRequest).mockResolvedValue({ open_machines: [], grants: [
      { id: 1, machine_id: 9, machine_name: "Mill 1", machine_type_name: null, granted_at: "2026-11-01T00:00:00Z", expires_at: "2026-12-21T07:59:00Z", status: "live" }] });
    render(<QueryClientProvider client={new QueryClient()}><MemberMachineAccess makerspaceId={3} timeZone="America/Los_Angeles" /></QueryClientProvider>);
    expect(await screen.findByText("Ends Dec 20, 2026")).toBeVisible();
    vi.unstubAllEnvs();
  });

  it("explains an empty list without mentioning training", async () => {
    vi.mocked(memberRequest).mockResolvedValue({ grants: [], open_machines: [] });
    show();
    expect(await screen.findByText(/You have not been given access to any machine yet/)).toBeVisible();
    expect(screen.queryByText(/certif|training|induction/i)).toBeNull();
  });

  it("keeps an unavailable list distinct from an empty one", async () => {
    vi.mocked(memberRequest).mockRejectedValue(new Error("Access unavailable"));
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("Access unavailable");
    expect(screen.queryByText(/You have not been given access/)).toBeNull();
  });
});

describe("tag-out notice on my machines (decision 977)", () => {
  it("shows Locked out under a machine held out for safety, for a grant and for an open machine", async () => {
    vi.mocked(memberRequest).mockResolvedValue({
      grants: [{ id: 2, machine_id: 9, machine_name: "Mill 1", machine_type_name: null, granted_at: "2026-11-01T00:00:00Z", expires_at: null, status: "live" }],
      open_machines: [{ id: 4, name: "Bench saw" }, { id: 5, name: "Lathe" }],
      tagged_out_machines: [{ machine_id: 9, since: "2026-11-20T10:00:00Z" }, { machine_id: 4, since: "2026-11-20T11:00:00Z" }],
    });
    show();
    await screen.findByText("Mill 1");
    expect(screen.getAllByText("Locked out")).toHaveLength(2);
  });
});

it("a required test that is not passed yet links to that test (persona-fx-workshop F2)", async () => {
  vi.mocked(memberRequest).mockResolvedValue({ grants: [], open_machines: [{ id: 4, name: "Bench saw" }], required_tests: [
    { machine_id: 4, machine_name: "Bench saw", quiz_title: "Saw safety", quiz_id: 12, passed: false },
    { machine_id: 5, machine_name: "Lathe", quiz_title: "Lathe safety", quiz_id: 13, passed: true },
    { machine_id: 6, machine_name: "Mill", quiz_title: null, quiz_id: null, passed: false }] });
  show();
  expect(await screen.findByRole("link", { name: "Take the test: Saw safety" })).toHaveAttribute("href", "/member?test=12#tests");
  expect(screen.getAllByRole("link")).toHaveLength(1);
});
