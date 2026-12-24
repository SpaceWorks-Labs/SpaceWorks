/** UX-B 1.0.0: membership-lifecycle conditions — errors never read as "none", destructive bulk work is confirmed,
 *  and an approved erasure refreshes the register and roster with the queue. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api";
import { BulkDecideBar } from "./BulkDecideBar";
import { ErasureQueue } from "./ErasureQueue";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");
const erasure = { id: 3, membership: 9, member_name: "Asha", member_email: "a@x.test", status: "requested", member_note: "", decision_note: "", created_at: "2026-11-01T10:00:00Z", decided_at: null };
function wrap(node: React.ReactNode, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return { client, ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>) };
}
beforeEach(() => { staffRequest.mockReset(); });

describe("erasure queue", () => {
  it("shows a failed load as an error with Retry, not as 'No erasure requests'", async () => {
    let fail = true;
    staffRequest.mockImplementation(async () => { if (fail) throw new Error("Network down"); return { count: 0, results: [] }; });
    wrap(<ErasureQueue makerspaceId={7} />);
    expect(await screen.findByText("Couldn't load erasure requests. Try again.")).toBeInTheDocument();
    expect(screen.queryByText("No erasure requests.")).toBeNull();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No erasure requests.")).toBeInTheDocument();
  });
  it("labels the status in words and refreshes register and roster after approval", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST" ? { ...erasure, status: "approved" } : { count: 2, results: [erasure, { ...erasure, id: 4, status: "rejected" }] });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const spy = vi.spyOn(client, "invalidateQueries");
    wrap(<ErasureQueue makerspaceId={7} />, client);
    expect(await screen.findByText("Rejected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Approve and erase" })).toHaveClass("desk-button-danger");
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve and erase" }));
    await waitFor(() => expect(spy.mock.calls.map(([filters]) => JSON.stringify(filters?.queryKey))).toEqual(expect.arrayContaining([
      JSON.stringify(["membership-l4", 7, "register"]), JSON.stringify(["members", 7])])));
  });
});

describe("erasure while something is still open (2263b)", () => {
  it("lists what is left and keeps the approval closed until it is finished", async () => {
    let blockers = [{ code: "active_loans", count: 2 }, { code: "unpaid_charges", count: 1 }];
    staffRequest.mockImplementation(async () => ({ count: 1, results: [{ ...erasure, blockers }] }));
    const { client } = wrap(<ErasureQueue makerspaceId={7} />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Tools or hardware not returned: 2")).toBeVisible();
    expect(within(dialog).getByText("Unpaid charges: 1")).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "Approve and erase" })).toBeDisabled();
    blockers = [];
    await client.invalidateQueries();
    await waitFor(() => expect(within(dialog).getByRole("button", { name: "Approve and erase" })).toBeEnabled());
    expect(posts()).toHaveLength(0);
  });
  it("shows what the server found when a tool went out after the dialog opened", async () => {
    let left: object[] = [];
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method !== "POST") return { count: 1, results: [{ ...erasure, blockers: left }] };
      left = [{ code: "active_loans", count: 1 }];
      throw new StructuredApiError(409, { code: "erasure_blocked", detail: "Open business", blockers: left });
    });
    wrap(<ErasureQueue makerspaceId={7} />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve and erase" }));
    expect(await within(dialog).findByText("Tools or hardware not returned: 1")).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "Approve and erase" })).toBeDisabled();
  });
});

describe("erasure queue pages", () => {
  it("reaches the request after the 24th", async () => {
    staffRequest.mockImplementation(async (path: string) => ({ count: 25,
      results: [path.endsWith("?page=2") ? { ...erasure, id: 99, member_name: "Last One" } : erasure] }));
    wrap(<ErasureQueue makerspaceId={7} />);
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    expect(await screen.findByText("Last One")).toBeInTheDocument();
  });
});

describe("bulk decide join requests", () => {
  const rows = [{ id: 1, kind: "request", state: "requested", user: { display_name: "Bo" } }, { id: 2, kind: "request", state: "requested", user: { display_name: "Cy" } }];
  it("confirms a bulk reject, showing the reason applicants will read, before sending it", async () => {
    staffRequest.mockResolvedValue([{ id: 1, ok: true, code: "" }, { id: 2, ok: false, code: "not_found" }]);
    wrap(<BulkDecideBar makerspaceId={7} rows={rows} onDone={() => {}} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Bo" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Cy" }));
    fireEvent.change(screen.getByLabelText("Reason for rejections (shown to the applicant)"), { target: { value: "Full this term" } });
    fireEvent.click(screen.getByRole("button", { name: "Reject 2" }));
    const dialog = await screen.findByRole("dialog", { name: "Reject 2 join requests?" });
    expect(within(dialog).getByText(/Full this term/)).toBeInTheDocument();
    expect(posts()).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(posts()).toHaveLength(1));
  });
  it("names refusal reasons in words, never raw codes", async () => {
    staffRequest.mockResolvedValue([{ id: 1, ok: true, code: "" }, { id: 2, ok: false, code: "not_found" }]);
    wrap(<BulkDecideBar makerspaceId={7} rows={rows} onDone={() => {}} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Bo" }));
    fireEvent.click(screen.getByRole("button", { name: "Approve 1" }));
    expect(await screen.findByText(/Not in your scope or no longer a member/)).toBeInTheDocument();
    expect(screen.queryByText(/not_found/)).toBeNull();
  });
});
