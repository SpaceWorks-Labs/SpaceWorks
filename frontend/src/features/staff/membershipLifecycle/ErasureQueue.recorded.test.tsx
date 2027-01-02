/** persona-fx-setup-r3 F4 (decision 2364): a request staff recorded names them, and the dialog says since when the person knows. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ErasureQueue } from "./ErasureQueue";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const row = { id: 1, membership: 2, member_name: "Ada", member_email: "ada@example.test", status: "requested", member_note: "E-mail of 3 March",
  decision_note: "", created_at: "2026-12-01T10:00:00Z", decided_at: null, blockers: [], recorded_by: null as string | null, told_at: null as string | null };
async function approve(change: Partial<typeof row>) {
  staffRequest.mockResolvedValue({ count: 1, results: [{ ...row, ...change }] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ErasureQueue makerspaceId={7} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
  return within(await screen.findByRole("dialog"));
}
const ago = (hours: number) => new Date(Date.now() - hours * 3600_000).toISOString();

it("names who recorded it and never quotes their reason as the member's words", async () => {
  await approve({ recorded_by: "Grace", told_at: ago(48) });
  expect(screen.getByText(/Recorded by Grace: E-mail of 3 March/)).toBeInTheDocument();
  expect(screen.queryByText(/“E-mail of 3 March”/)).toBeNull();
});

it("warns while the person has known for less than a day, and still allows the approval", async () => {
  const dialog = await approve({ recorded_by: "Grace", told_at: ago(2) });
  expect(dialog.getByText(/This person was told about the request on/)).toBeVisible();
  expect(dialog.getByText(/less than a day ago/)).toBeVisible();
  expect(dialog.getByRole("button", { name: "Approve and erase" })).toBeEnabled();
});

it("only states the day after that, and says so when nobody told them", async () => {
  const dialog = await approve({ recorded_by: "Grace", told_at: ago(30) });
  expect(dialog.getByText(/This person was told about the request on/)).toBeVisible();
  expect(dialog.queryByText(/less than a day ago/)).toBeNull();
});

it("says so when the person was not told", async () => {
  const dialog = await approve({ recorded_by: "", told_at: null });
  expect(dialog.getByText(/This person was not told about the request/)).toBeVisible();
  expect(screen.getByText(/Recorded by staff/)).toBeInTheDocument();
});

it("shows a member's own request as before", async () => {
  const dialog = await approve({});
  expect(screen.getByText(/“E-mail of 3 March”/)).toBeInTheDocument();
  expect(dialog.queryByText(/told about the request/)).toBeNull();
});
