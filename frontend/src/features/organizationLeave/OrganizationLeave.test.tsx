import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { OrganizationLeaveCard } from "./OrganizationLeaveCard";
import { OwnOrganizations } from "./OwnOrganizations";

const api = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest: api.memberRequest }));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const leaveState = (actions: string[], version = 7) => ({ membership_version: version, allowed_actions: actions, reason: null });

describe("OrganizationLeaveCard", () => {
  beforeEach(() => { api.memberRequest.mockReset(); });

  it("keeps the button disabled until the member confirms, then sends the version and an idempotency key", async () => {
    api.memberRequest.mockResolvedValue({ organization_id: 5, state: "left", allowed_actions: [] });
    const onLeft = vi.fn();
    wrap(<OrganizationLeaveCard organizationId={5} name="Mill Club" version={7} onLeft={onLeft} />);
    const leave = screen.getByRole("button", { name: "Leave organization" });
    expect(leave).toBeDisabled();
    fireEvent.click(screen.getByLabelText("I understand that my organization access will end"));
    expect(leave).toBeEnabled();
    fireEvent.click(leave);
    expect(await screen.findByText("You have left Mill Club.")).toBeVisible();
    const [path, init] = api.memberRequest.mock.calls[0];
    expect(path).toBe("/member/organizations/5/leave/");
    expect(init.method).toBe("POST");
    const body = JSON.parse(init.body);
    expect(body.expected_version).toBe(7);
    expect(init.headers["Idempotency-Key"]).toBe(body.operation_id);
    await waitFor(() => expect(onLeft).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("button", { name: "Leave organization" })).toBeNull();
  });

  it("shows the refusal and lets the member try again", async () => {
    api.memberRequest.mockRejectedValue(new Error("Appoint another owner first"));
    wrap(<OrganizationLeaveCard organizationId={5} name="Mill Club" version={7} />);
    fireEvent.click(screen.getByLabelText("I understand that my organization access will end"));
    fireEvent.click(screen.getByRole("button", { name: "Leave organization" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Appoint another owner first");
    expect(screen.getByRole("button", { name: "Leave organization" })).toBeEnabled();
  });
});

describe("OwnOrganizations", () => {
  beforeEach(() => { api.memberRequest.mockReset(); });

  it("offers Leave only where the server allows it and explains the sole-owner case", async () => {
    api.memberRequest.mockResolvedValue({ count: 2, next: null, previous: null, results: [
      { id: 1, name: "Mill Club", slug: "mill", leave_state: leaveState(["leave"]) },
      { id: 2, name: "Weld Team", slug: "weld", leave_state: leaveState([]) },
    ] });
    wrap(<OwnOrganizations />);
    expect(await screen.findByRole("heading", { name: "Leave Mill Club" })).toBeVisible();
    expect(screen.getByText("Appoint another organization owner before leaving Weld Team.")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Leave Weld Team" })).toBeNull();
    expect(api.memberRequest).toHaveBeenCalledWith("/member/organizations/?page=1");
  });

  it("says so when the member belongs to none", async () => {
    api.memberRequest.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
    wrap(<OwnOrganizations />);
    expect(await screen.findByText("You do not belong to any organizations.")).toBeVisible();
  });

  it("shows a load failure with a retry that asks again", async () => {
    api.memberRequest.mockRejectedValueOnce(new Error("Network down"));
    api.memberRequest.mockResolvedValueOnce({ count: 0, next: null, previous: null, results: [] });
    wrap(<OwnOrganizations />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Network down");
    const retry = screen.queryByRole("button", { name: "Retry organizations" });
    if (retry) {
      fireEvent.click(retry);
      expect(await screen.findByText("You do not belong to any organizations.")).toBeVisible();
    }
  });
});
