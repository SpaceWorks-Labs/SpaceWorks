import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { memberRequest, staffRequest, StructuredApiError } from "../../lib/api";
import { LostFoundDesk } from "./lostFound/LostFoundDesk";
import type { StaffItem } from "./lostFound/api";
import { NoticeForm } from "./notices/NoticeForm";
import type { StaffNotice } from "./notices/api";
import { MemberPausePanel } from "./pause/MemberPausePanel";
import { PauseDesk } from "./pause/PauseDesk";
import { PauseForm } from "./pause/PauseForm";

vi.mock("../../lib/api", async (original) => ({
  ...(await original<typeof import("../../lib/api")>()), memberRequest: vi.fn(), staffRequest: vi.fn(),
}));

const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const staffItem = (over: Partial<StaffItem> = {}): StaffItem => ({ id: 1, description: "Blue hoodie", details: "", found_on: "2026-11-18",
  found_location: "Workshop bench", status: "found", claim_requested_by: 7, claim_requested_by_name: "Sam Young", claim_requested_at: null, claim_note: "",
  claimed_by: null, claimed_by_label: "", claimed_at: null, disposed_at: null, disposal_note: "", created_at: "2026-11-18T09:00:00Z", ...over });

beforeEach(() => { vi.mocked(memberRequest).mockReset(); vi.mocked(staffRequest).mockReset(); });
afterEach(() => { vi.useRealTimers(); });

it("P1-F10 Pause Desk and Lost and Found button names start with their visible label", async () => {
  vi.mocked(staffRequest).mockResolvedValue({ count: 1, next: null, results: [{ id: 4, membership: 12, member_name: "Sam Young", status: "active",
    starts_at: "2026-11-20T09:00:00Z", resume_at: "2026-12-05T00:00:00Z", resumed_at: null, shifted_seconds: null, reason: "", requested_by_member: false }] });
  const desk = wrap(<PauseDesk makerspaceId={3} />);
  expect(await screen.findByRole("button", { name: /^Resume now/ })).toHaveTextContent("Resume now");
  desk.unmount();

  vi.mocked(staffRequest).mockReset().mockResolvedValue({ count: 1, results: [staffItem()] });
  wrap(<LostFoundDesk makerspaceId={3} />);
  const handOver = await screen.findByRole("button", { name: /^Hand over to Sam Young/ });
  expect(handOver).toHaveTextContent("Hand over to Sam Young");
  expect(screen.getByRole("button", { name: /^Decline claim/ })).toHaveTextContent("Decline claim");
});

it("P1-F11 places a server resume_on error on the Resumes on field through the member pause panel", async () => {
  vi.mocked(memberRequest).mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "POST") throw new StructuredApiError(400, { resume_on: ["Choose a later day."] });
    return { pause: null, can_start: true };
  });
  wrap(<MemberPausePanel makerspaceId={3} />);
  fireEvent.change(await screen.findByLabelText("Resumes on"), { target: { value: "2026-12-20" } });
  fireEvent.click(screen.getByRole("button", { name: "Pause my membership" }));
  const message = await screen.findByText("Choose a later day.");
  expect(screen.getByLabelText("Resumes on").getAttribute("aria-describedby")).toContain(message.id);
  expect(screen.getByLabelText("Resumes on")).toBeInvalid();
});

it("P1-F11 places server title and link errors on the notice form fields", () => {
  const error = new StructuredApiError(400, { title: ["Too long."], link_url: ["Enter a valid https link."] });
  render(<NoticeForm editing={null} busy={false} error={error} onSubmit={() => undefined} onCancel={() => undefined} />);
  const title = screen.getByLabelText("Title");
  const link = screen.getByLabelText("Link (optional)");
  expect(title.getAttribute("aria-describedby")).toContain(screen.getByText("Too long.").id);
  expect(link.getAttribute("aria-describedby")).toContain(screen.getByText("Enter a valid https link.").id);
});

it("P1-F16 sets the Resumes on minimum from the space's zone, not the browser's", () => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-18T23:00:00Z") });
  const submit = { busy: false, error: null, submitLabel: "Pause", onSubmit: () => undefined };
  const east = render(<PauseForm {...submit} timeZone="Pacific/Kiritimati" />);
  expect(east.getByLabelText("Resumes on")).toHaveAttribute("min", "2026-12-20");
  east.unmount();
  const west = render(<PauseForm {...submit} timeZone="Pacific/Pago_Pago" />);
  expect(west.getByLabelText("Resumes on")).toHaveAttribute("min", "2026-12-19");
});

it("P1-F17 clearing Shows from while editing sends the current instant as the start", () => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-18T10:00:00Z") });
  const onSubmit = vi.fn();
  const notice = { id: 9, title: "Open night", body: "", link_url: "", link_label: "", pinned: false, audience: "members", status: "scheduled",
    starts_local: "2027-01-05T18:00", ends_local: null } as unknown as StaffNotice;
  render(<NoticeForm editing={notice} busy={false} error={null} onSubmit={onSubmit} onCancel={() => undefined} />);
  fireEvent.change(screen.getByLabelText("Shows from (optional)"), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(onSubmit).toHaveBeenCalledTimes(1);
  const sent = onSubmit.mock.calls[0][0];
  expect(sent.starts_at).toBe("2026-12-18T10:00:00.000Z");
  expect(sent).not.toHaveProperty("starts_local");
});
