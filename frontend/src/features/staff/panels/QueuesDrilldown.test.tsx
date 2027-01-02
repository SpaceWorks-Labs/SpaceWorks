import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StaffListContext } from "../StaffListContext";
import { Queues } from "./Queues";
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
vi.mock("./QueuesModals", () => ({ AssignIssueModal: () => null, RejectRequestModal: () => null, ReturnDueModal: () => null, ReturnRequestModal: () => null }));
vi.mock("./QueuesAcceptModal", () => ({ AcceptRequestModal: () => null }));
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ count: 0, results: [] }); });
it.each([["pending", "Pending review", "pending-requests"], ["accepted", "Ready for handover", "accepted-requests"]])("narrows %s to one queue through URL state", async (queue, heading, endpoint) => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[`/admin/requests?queue=${queue}`]}><StaffListContext.Provider value={{ ownerName: "Manager", canShare: true, isSuperadmin: true }}><Queues makerspace={{ id: 7 } as never} guestOnly={false} /></StaffListContext.Provider></MemoryRouter></QueryClientProvider>);
  expect(screen.getByText(heading)).toBeVisible();
  expect(screen.getByRole("link", { name: heading })).toHaveAttribute("aria-current", "page");
  expect(screen.queryByRole("region", { name: "Active loans" })).not.toBeInTheDocument();
  // DEEP-UX-1: the Overdue badge's own read (active-loans?overdue=true) is not a queue read.
  const queues = () => staffRequest.mock.calls.filter(([path]) => /\/(pending-requests|accepted-requests|active-loans|request-history)\?/.test(path) && !path.includes("overdue=true"));
  await waitFor(() => expect(queues()).toHaveLength(1));
  expect(queues()[0][0]).toContain(`/admin/makerspace/7/${endpoint}?`);
});
