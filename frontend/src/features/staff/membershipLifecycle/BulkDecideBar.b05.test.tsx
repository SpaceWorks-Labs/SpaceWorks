import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { lifecycleApi } from "../membershipLifecycleApi";
import { BulkDecideBar } from "./BulkDecideBar";

describe("rows the bulk decision did not change (backend-B05-r11)", () => {
  it("says why, per person, in plain words", async () => {
    vi.spyOn(lifecycleApi, "bulkDecide").mockResolvedValue([
      { id: 1, ok: false, code: "membership_payment_being_checked", detail: "Confirm or reject the recorded payment first." },
      { id: 2, ok: false, code: "not_found" },
    ]);
    const rows = [1, 2].map((id) => ({ id, kind: "request", state: "requested", user: { display_name: id === 1 ? "Asha" : "Ben" } }));
    render(<QueryClientProvider client={new QueryClient()}><BulkDecideBar makerspaceId={7} rows={rows} onDone={() => {}} /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("checkbox", { name: "Asha" }));
    fireEvent.click(screen.getByRole("button", { name: "Approve 1" }));
    expect(await screen.findByText("Asha: Confirm or reject the recorded payment first.")).toBeVisible();
    expect(screen.getByText("Ben: Not in your scope or no longer a member")).toBeVisible();
    expect(screen.queryByText(/membership payment being checked/)).toBeNull();
  });
});
