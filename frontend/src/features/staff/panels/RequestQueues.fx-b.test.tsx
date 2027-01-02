import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { StaffListContext } from "../StaffListContext";
import { Queues } from "./Queues";
import type { AssignIssueValues } from "./QueuesModalTypes";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));
vi.mock("./QueuesModals", () => ({
  AssignIssueModal: ({ open, error, onSubmit }: { open: boolean; error: string; onSubmit: (values: AssignIssueValues) => void }) => open && <>
    <button type="button" onClick={() => onSubmit({
      boxCode: "box-a", evidenceId: 71, remark: "", rejects: [], assetQrPayloads: [],
      issueQuantities: { 1: 1 }, shortReason: "Only one needed",
    })}>Confirm quick handover</button>
    {error ? <p role="alert">{error}</p> : null}
  </>,
  RejectRequestModal: () => null, ReturnDueModal: () => null, ReturnRequestModal: () => null,
}));

const accepted = { id: 42, status: "accepted", requested_for: "Workshop", requester_username: "ada",
  return_due_at: null, items: [{ id: 1, product_id: 3, product_name: "Drill", accepted_quantity: 2, requested_quantity: 2 }] };
const pending = { ...accepted, status: "pending_approval", items: [...accepted.items,
  { id: 2, product_id: 4, product_name: "Archived meter", accepted_quantity: 0, requested_quantity: 1 }] };
const empty = { count: 0, results: [] };

beforeEach(() => { request.mockReset(); });

function mount(queue: "pending" | "accepted") {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[`/admin/requests?queue=${queue}`]}>
      <StaffListContext.Provider value={{ ownerName: "Desk", canShare: false,
        actions: ["accept_request", "issue_request", "assign_box", "upload_evidence"] }}>
        <Queues makerspace={{ id: 7 } as never} guestOnly={false} />
      </StaffListContext.Provider>
    </MemoryRouter>
  </QueryClientProvider>);
}

async function openQuickHandover() {
  await screen.findByText("Workshop");
  fireEvent.click(screen.getByRole("button", { name: "More actions for request #42" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Assign + issue (quick form)" }));
  fireEvent.click(screen.getByRole("button", { name: "Confirm quick handover" }));
}

it("sends the actual issue count, reason and confirmed box with the evidence", async () => {
  request.mockImplementation(async (path: string) => path.endsWith("/assign-box")
    ? { ...accepted, assigned_box_id: 53 } : path.includes("/accepted-requests?")
      ? { count: 1, results: [accepted] } : empty);
  mount("accepted");
  await openQuickHandover();
  await waitFor(() => {
    const call = request.mock.calls.find(([path]) => path === "/admin/requests/42/issue");
    expect(call).toBeDefined();
    expect(JSON.parse(call![1].body)).toMatchObject({
      evidence_id: 71, expected_box_id: 53, issue_quantities: { 1: 1 }, short_reason: "Only one needed",
    });
  });
});

it("names the box holder on assignment conflict and does not issue the request", async () => {
  request.mockImplementation(async (path: string) => {
    if (path.endsWith("/assign-box")) throw new StructuredApiError(409, {
      code: "box_unavailable", detail: "Box is already assigned to open request #19. Scan or choose a different box.",
    });
    return path.includes("/accepted-requests?") ? { count: 1, results: [accepted] } : empty;
  });
  mount("accepted");
  await openQuickHandover();
  expect(await screen.findByText(/already assigned to open request #19/)).toBeVisible();
  expect(request.mock.calls.some(([path]) => path === "/admin/requests/42/issue")).toBe(false);
});

it("keeps the review open after an archive refusal and accepts only the remaining line", async () => {
  const decisions = vi.fn<(payload: object) => void>();
  request.mockImplementation(async (path: string, options?: RequestInit) => {
    if (path.endsWith("/42/accept")) {
      const payload = JSON.parse(String(options?.body));
      decisions(payload);
      if (payload.accepted_quantities[1].quantity) throw new StructuredApiError(400, {
        code: "product_archived", detail: "Archived meter was archived. Decline that line before accepting the request.",
      });
      return accepted;
    }
    return path.includes("/pending-requests?") ? { count: 1, results: [pending] } : empty;
  });
  mount("pending");
  fireEvent.click(await screen.findByRole("button", { name: "Accept" }));
  const dialog = await screen.findByRole("dialog", { name: "Accept request #42" });
  fireEvent.submit(dialog.querySelector("form")!);
  expect(await within(dialog).findByText(/Decline that line/)).toBeVisible();
  fireEvent.change(within(dialog).getByRole("spinbutton", { name: /Archived meter/ }), { target: { value: "0" } });
  fireEvent.submit(dialog.querySelector("form")!);
  await waitFor(() => expect(decisions).toHaveBeenLastCalledWith({
    accepted_quantities: [{ item_id: 1, quantity: 2 }, { item_id: 2, quantity: 0 }],
  }));
});
