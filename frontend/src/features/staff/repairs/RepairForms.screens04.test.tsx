import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { IssueDetail } from "./IssueDetail";
import { MyWorkOrders } from "./MyWorkOrders";
import { OpenIssueDialog } from "./OpenIssueDialog";

const { staffRequest, uploadToStorage } = vi.hoisted(() => ({ staffRequest: vi.fn(), uploadToStorage: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../printing/publicApi", async original => ({ ...(await original<object>()), uploadToStorage }));

const issue = { id: 9, area: "machines", subject_type: "machine", subject_id: 2, subject_label: "Laser A", source: "machine_job", title: "Lens cracked",
  state: "in_progress", priority: "high", quote_state: "none", reporter_name: "Asha", assignees: [], work_order_id: null, created_at: "2026-11-01T10:00:00Z",
  updated_at: "2026-11-01T10:00:00Z", fixed_at: null, closed_at: null, description: "", resolution: "", reporter_email: "", quote_amount: null, quote_currency: "",
  quote_note: "", quote_contact_id: null, payout_entry_id: null, reporter_notified_at: null, photos: [], dispatches: [], parts: [], events: [],
  viewer_role: "technician", default_contact_ids: [] };
const down = () => new StructuredApiError(500, { detail: "Server error." });
const show = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
const presigns = () => staffRequest.mock.calls.filter(([path]) => String(path).endsWith("/issues/photos"));

beforeEach(() => { staffRequest.mockReset(); uploadToStorage.mockReset(); uploadToStorage.mockResolvedValue(undefined); });

it("keeps uploaded photos when the save is refused, and never shows one step's error in the next (screens-04 F28)", async () => {
  let token = 0;
  const saves: unknown[] = [];
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.endsWith("/issues/photos")) return { photo_token: `t${++token}`, upload: { upload_url: "u", fields: {} }, max_bytes: 9_000_000 };
    if (init?.method === "POST") { saves.push(JSON.parse(String(init.body))); throw new Error("This step was refused."); }
    return issue;
  });
  show(<IssueDetail id={9} makerspaceId={4} onBack={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "Mark fixed" }));
  let dialog = within(await screen.findByRole("dialog", { name: "Mark fixed" }));
  for (const box of dialog.getAllByRole("textbox")) fireEvent.change(box, { target: { value: "Replaced the lens" } });
  const files = Array.from({ length: 7 }, (_, index) => new File(["x"], `${index}.jpg`, { type: "image/jpeg" }));
  fireEvent.change(dialog.getByLabelText(/Photos/), { target: { files } });
  expect(dialog.getByRole("alert")).toHaveTextContent("You chose 7 photos. Only the first 6 are attached");
  fireEvent.click(dialog.getByRole("button", { name: "Mark fixed" }));
  expect(await dialog.findByText("This step was refused.")).toBeVisible();
  expect(presigns()).toHaveLength(6);
  await waitFor(() => expect(dialog.getByRole("button", { name: "Mark fixed" })).toBeEnabled());
  fireEvent.click(dialog.getByRole("button", { name: "Mark fixed" }));
  await waitFor(() => expect(saves).toHaveLength(2));
  expect(presigns()).toHaveLength(6);
  expect((saves[1] as { photos: string[] }).photos).toEqual((saves[0] as { photos: string[] }).photos);

  await waitFor(() => expect(dialog.getByRole("button", { name: "Cancel" })).toBeEnabled());
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByText("This step was refused.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /More actions/ }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Add a remark" }));
  dialog = within(await screen.findByRole("dialog", { name: "Add a remark" }));
  expect(dialog.queryByRole("alert")).toBeNull();
});

it("a list that could not load says so with a retry instead of an empty choice (F28)", async () => {
  staffRequest.mockRejectedValueOnce(down()).mockResolvedValue({ results: [{ id: 2, name: "Laser A", machine_type: { name: "Laser" } }] });
  show(<OpenIssueDialog makerspaceId={4} onClose={vi.fn()} onOpened={vi.fn()} />);
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("option", { name: "Laser A · Laser" })).toBeInTheDocument();
});

it("work orders that could not load are an error with a retry, not an empty page (F13)", async () => {
  staffRequest.mockRejectedValueOnce(down()).mockResolvedValue({ count: 1, next: null, previous: null, results: [{ id: 31, subject_label: "Laser A", title: "Replace belt", status: "open", due_on: null }] });
  show(<MyWorkOrders makerspaceId={4} />);
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Replace belt")).toBeVisible();
});
