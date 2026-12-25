import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { MembershipWaiverPanel } from "./MembershipWaiverPanel";
vi.mock("../../lib/api", () => ({ staffRequest: vi.fn() }));
function show() { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MembershipWaiverPanel makerspaceId={3} /></QueryClientProvider>); }
describe("MembershipWaiverPanel", () => {
  beforeEach(() => { vi.mocked(staffRequest).mockReset(); });
  it("loads the current waiver, publishes a new version and deactivates it", async () => {
    vi.mocked(staffRequest).mockResolvedValue({ has_waiver: true, version: "v1", body: "Be careful" }); show();
    expect(await screen.findByLabelText("Waiver text")).toHaveValue("Be careful");
    expect(screen.getByRole("button", { name: "Publish waiver" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.change(screen.getByLabelText("Waiver version"), { target: { value: "v2" } }); fireEvent.click(screen.getByRole("button", { name: "Publish waiver" }));
    // screens-01b F14: it can make every acceptance out of date, so it asks first.
    fireEvent.click(within(screen.getByRole("dialog", { name: "Publish this waiver?" })).getByRole("button", { name: "Publish waiver" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/waiver", { method: "PUT", body: JSON.stringify({ version: "v2", body: "Be careful" }) }));
    await waitFor(() => { expect(screen.getByText("Deactivate waiver")).toBeEnabled(); expect(screen.getByText("Deactivate waiver")).not.toHaveAttribute("aria-disabled"); }); fireEvent.click(screen.getByText("Deactivate waiver"));
    // Decision 1121: deactivating confirms first and says what changes.
    expect(screen.getByRole("dialog", { name: "Deactivate the waiver?" })).toHaveTextContent("New members join without accepting a waiver.");
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Deactivate waiver" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/waiver", { method: "PUT", body: JSON.stringify({ clear: true }) }));
  });
  // persona-fx-membership F6: "Remind unsigned" asks first, then sends the space's own action.
  it("reminds the members who have not accepted the waiver", async () => {
    vi.mocked(staffRequest).mockResolvedValue({ has_waiver: true, version: "v1", body: "Be careful", reminded: 12 }); show();
    fireEvent.click(await screen.findByRole("button", { name: /^Remind unsigned members/ }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Remind unsigned members?" })).getByRole("button", { name: "Send reminder" }));
    expect(await screen.findAllByText("Reminder queued for 12 members.")).not.toHaveLength(0);
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/waiver", { method: "PUT", body: JSON.stringify({ remind: true }) });
  });
  it("explains when no waiver is active", async () => { vi.mocked(staffRequest).mockResolvedValue({ has_waiver: false }); show(); expect(await screen.findByText("No active waiver.")).toBeVisible(); });
  it("shows loading and errors", async () => { vi.mocked(staffRequest).mockRejectedValue(new Error("Waiver unavailable")); show(); expect(screen.getByText("Loading current waiver…")).toBeVisible(); expect(await screen.findByRole("alert")).toHaveTextContent("Waiver unavailable"); });
});
