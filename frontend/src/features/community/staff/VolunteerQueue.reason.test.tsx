import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest, staffRequest } from "../../../lib/api";
import { VolunteerLog } from "../member/VolunteerLog";
import { VolunteerQueue } from "./VolunteerQueue";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn(), memberRequest: vi.fn() }));

const entry = { id: 2, member: 9, member_name: "Ada", minutes: 300, worked_on: "2026-11-08", description: "Tidied", source: "manual",
  status: "pending", reviewed_at: null, review_note: "", created_at: "2026-11-08T00:00:00Z" };
const mount = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
beforeEach(() => { vi.mocked(staffRequest).mockReset(); vi.mocked(memberRequest).mockReset(); });

// screens-07 F7: the member saw a red "Rejected" and never learned why.
it("sends the reason staff give with a rejection", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path: string) => path.includes("/volunteer-hours?")
    ? { count: 1, next: null, previous: null, results: [entry] } : { count: 0, next: null, previous: null, results: [] });
  mount(<VolunteerQueue makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
  const dialog = await screen.findByRole("dialog", { name: "Reject" });
  fireEvent.change(within(dialog).getByLabelText("Reason (optional)"), { target: { value: " Wrong day " } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/volunteer-hours/2/decide",
    { method: "POST", body: JSON.stringify({ approve: false, note: "Wrong day" }) }));
});

it("shows the member why their hours were rejected", async () => {
  vi.mocked(memberRequest).mockImplementation(async (path: string) => path.endsWith("/volunteer-hours")
    ? [{ ...entry, status: "rejected", review_note: "Wrong day" }] : []);
  mount(<VolunteerLog makerspaceId={3} />);
  expect(await screen.findByText("Reason from staff: Wrong day")).toBeVisible();
});
