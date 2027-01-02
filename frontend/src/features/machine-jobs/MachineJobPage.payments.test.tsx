import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { MachineJobPage } from "./MachineJobPage";
import type { MemberJob } from "./types";

const api = vi.hoisted(() => ({ fetchMyJob: vi.fn(), approveQuote: vi.fn(), declineQuote: vi.fn(), resubmitJob: vi.fn(), fetchJobTypes: vi.fn() }));
vi.mock("./api", async original => ({ ...(await original<object>()), ...api }));
vi.mock("./MemberJobsShell", () => ({ MemberJobsShell: ({ children }: { children: (context: object) => ReactNode }) => <>{children({
  slug: "lab", makerspaceId: 1, ready: true, bootstrapError: false, path: (part = "") => `/m/lab/${part}` })}</> }));
vi.mock("../members/MemberPaymentOffline", () => ({ useUpiQr: (value: string | null) => value ? `blob:${value}` : null }));
vi.mock("../machine-service/api", () => ({ cancelOwnServiceRequest: vi.fn() }));

const local = (day: number, hour: number) => new Date(2026, 10, day, hour, 0).toISOString();
function job(overrides: Partial<MemberJob> = {}): MemberJob {
  return { id: 7, public_token: "tok", makerspace_id: 1, queue_id: 3, can_cancel: true, title: "Bracket", status: "accepted", label: "in_queue", machine_type_name: "3D printer",
    machine_name: "", position: 3, eta: null, timeline: [{ step: "submitted", at: local(1, 9) }, { step: "in_queue", at: local(1, 10) }],
    changes_message: "", quote: null, quote_expires_at: null, awaiting_payment: false, reason: "", fail_code: "", failure_outcome: "",
    pickup_code: "", pickup_location: "", copies: 2, needed_by: null, created_at: local(1, 9), ...overrides };
}
const quote = { total: "120.00", currency: "inr", lines: [{ label: "Machine time", net: "100.00" }, { label: "Filament", net: "20.00" }], digest: "d1" };

// UIUX-AUDIT-1.0.0 (UX-A): approving a quote raises a charge; the member's Payments list must refresh,
// or "Pay now" lands on "Nothing to pay" for up to the 30 s stale time.
it("refreshes the member's payments after the quote is approved", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 10, 2, 9, 0));
  Object.values(api).forEach(fn => fn.mockReset());
  api.fetchMyJob.mockResolvedValue(job({ status: "quoted", label: "quote_sent", position: null, quote }));
  api.approveQuote.mockResolvedValue(job({ status: "quoted", label: "quote_sent", awaiting_payment: true, quote }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member/machine-jobs/7"]}><Routes>
    <Route path="/m/:slug/member/machine-jobs/:jobId" element={<MachineJobPage />} />
  </Routes></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Approve quote" }));
  expect(await screen.findByRole("heading", { name: "Awaiting payment" })).toBeInTheDocument();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "lab", "payments"] });
  vi.useRealTimers();
});
