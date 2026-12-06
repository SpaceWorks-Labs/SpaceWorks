import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LockedOutBanner } from "./LockedOutBanner";
import { TagOutPanel } from "./TagOutPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest }));

const row = { id: 3, reason: "Guard cracked", started_at: "2026-11-01T09:00:00Z", ended_at: null, started_by_name: "Sam", ended_by_name: null };
const free = { tagged_out: false, current: null, history: [{ ...row, id: 2, reason: "Old fault", ended_at: "2026-10-02T09:00:00Z", ended_by_name: "Kim" }], can_tag_out: true, can_release: true };
const held = { tagged_out: true, current: row, history: [row], can_tag_out: true, can_release: true };
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);

describe("tag-out panel", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("tags a machine out with a reason and shows earlier tag-outs", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST" ? held : free);
    wrap(<TagOutPanel makerspaceId={1} machineId={4} />);
    expect(await screen.findByText("Old fault")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Guard cracked" } });
    fireEvent.click(screen.getByRole("button", { name: "Tag out machine" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machines/4/tagout",
      { method: "POST", body: JSON.stringify({ reason: "Guard cracked" }) }));
    expect(await screen.findByText("Locked out")).toBeVisible();
  });

  it("releases only with a sign-off note", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST" ? free : held);
    wrap(<TagOutPanel makerspaceId={1} machineId={4} />);
    const button = await screen.findByRole("button", { name: "Sign off and release" });
    expect(button).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Sign-off note"), { target: { value: "Guard replaced" } });
    fireEvent.click(button);
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machines/4/tagout/release",
      { method: "POST", body: JSON.stringify({ note: "Guard replaced" }) }));
  });

  it("tells an operator without release authority that a manager must sign off", async () => {
    staffRequest.mockResolvedValue({ ...held, can_release: false });
    wrap(<TagOutPanel makerspaceId={1} machineId={4} />);
    expect(await screen.findByText("A machine manager must sign this off to release it.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Sign off and release" })).toBeNull();
  });

  it("shows members the locked-out banner", () => {
    render(<LockedOutBanner since="2026-11-01T09:00:00Z" />);
    expect(screen.getByRole("status")).toHaveTextContent("locked out for safety");
  });
});
