import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { ImportReviewQueue } from "./ImportReviewQueue";

// UX-B 1.0.0 open P2: rejecting an imported row cancels it for good, so it is confirmed and a refusal shows in the dialog.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api")), staffRequest }));

const tree = { levels: [], templates: [], limit: null, used: 1, scoped: false, units: [
  { id: 2, parent_id: null, name: "Kochi", slug: "kochi", code: "KOCHI", level: 0, level_name: "", path: "/KOCHI/", sort_order: 0, archived: false, has_payment_instructions: false }] };
const ravi = { id: 40, unit_id: 2, review_status: "pending", row_status: "pending", name: "Ravi", email: "ravi@example.test", created_at: "2026-11-01T10:00:00Z" };

function routes(reject: () => Promise<unknown> = async () => ({ id: 40, review_status: "rejected" })) {
  staffRequest.mockImplementation((path: string) => {
    if (path.endsWith("/member-import-reviews")) return Promise.resolve({ count: 1, results: [ravi] });
    if (path.endsWith("/reject")) return reject();
    return Promise.resolve(tree);
  });
}

function setup() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <ImportReviewQueue makerspaceId={4} />
  </QueryClientProvider>);
}

async function openReject() {
  expect(await screen.findByText("Ravi")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Reject" }));
  return screen.getByRole("dialog", { name: "Reject this imported row?" });
}

beforeEach(() => { staffRequest.mockReset(); });

describe("import review reject", () => {
  it("names the row and says no invitation is sent before rejecting", async () => {
    routes();
    setup();
    const dialog = await openReject();
    expect(dialog).toHaveTextContent("The row for Ravi is cancelled and no invitation is sent. To add this person later, import them again.");
    expect(staffRequest).not.toHaveBeenCalledWith(expect.stringMatching(/\/reject$/), expect.anything());
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/member-import-reviews/40/reject", { method: "POST" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("sends nothing when cancelled", async () => {
    routes();
    setup();
    fireEvent.click(within(await openReject()).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(staffRequest).not.toHaveBeenCalledWith(expect.stringMatching(/\/reject$/), expect.anything());
  });

  it("shows the refusal inside the dialog and keeps the row waiting", async () => {
    routes(() => Promise.reject(new StructuredApiError(400, { code: "member_unit_missing", detail: "unit gone" })));
    setup();
    const dialog = await openReject();
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    expect(await within(dialog).findByText("Choose an active unit in this space.")).toBeVisible();
    expect(screen.getByText("Ravi")).toBeInTheDocument();
  });
});
