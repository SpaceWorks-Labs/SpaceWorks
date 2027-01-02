import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { StaffListContext } from "../StaffListContext";
import { Queues } from "./Queues";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
vi.mock("./QueuesAcceptModal", () => ({
  AcceptRequestModal: ({ open, onSubmit }: { open: boolean; onSubmit: (rows: unknown[]) => void }) =>
    open ? <button onClick={() => onSubmit([{ item_id: 5, quantity: 2 }])}>Submit accept</button> : null,
}));

it("marks the affected request, product and scoped audit cache stale after accepting a request", async () => {
  const pending = {
    id: 42, status: "pending_approval", requester_username: "ada", requested_for: "Workshop",
    return_due_at: null, return_reminder_sent_at: null,
    items: [{ id: 5, product_id: 21, product_name: "Drill", requested_quantity: 2, accepted_quantity: 0 }],
  };
  staffRequest.mockImplementation(async (path: string) => {
    if (path === "/admin/requests/42/accept") return { ...pending, status: "accepted" };
    return path.includes("pending-requests") ? { count: 1, results: [pending] } : { count: 0, results: [] };
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const affected = [["request-timeline", 42], ["chain-of-custody", 21], ["audit", "page=2&makerspace=7"]];
  const other = [["request-timeline", 99], ["chain-of-custody", 22], ["audit", "makerspace=8&page=1"]];
  for (const key of [...affected, ...other]) client.setQueryData(key, {});
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={["/admin/requests?queue=pending"]}>
      <StaffListContext.Provider value={{ ownerName: "Desk", canShare: false, actions: ["accept_request", "reject_request"] }}>
        <Queues makerspace={{ id: 7 } as never} guestOnly={false} />
      </StaffListContext.Provider>
    </MemoryRouter>
  </QueryClientProvider>);
  fireEvent.click((await screen.findAllByRole("button", { name: "Accept" }))[0]);
  fireEvent.click(screen.getByRole("button", { name: "Submit accept" }));
  await waitFor(() => {
    for (const key of affected) expect(client.getQueryState(key)?.isInvalidated).toBe(true);
  });
  for (const key of other) expect(client.getQueryState(key)?.isInvalidated).toBe(false);
});
