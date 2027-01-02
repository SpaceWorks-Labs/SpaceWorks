import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { useCardMemberships } from "./api";
import { IssueRoster } from "./IssueRoster";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const member = (id: number, username: string) => ({ id, user: { username }, status: "active" });
const wrap = (client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) =>
  ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;

beforeEach(() => { staffRequest.mockReset(); });

it("asks for one page of the member list and keys the cache by that page (decision 2096)", async () => {
  staffRequest.mockResolvedValue({ count: 30, next: "p3", previous: "p1", results: [member(5, "ada")] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { result } = renderHook(() => useCardMemberships(4, 2), { wrapper: wrap(client) });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/memberships?page=2");
  expect(client.getQueryData(["staff", "memberships", 4, 2])).toMatchObject({ count: 30 });
});

it("asks the server for members without a live card, so the roster covers every page (paged-lists-r1 F2)", async () => {
  staffRequest.mockResolvedValue({ count: 26, next: "p2", previous: null, results: [member(5, "ada")] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { result } = renderHook(() => useCardMemberships(4, 1, true), { wrapper: wrap(client) });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/4/memberships?has_active_card=false&page=1");
  expect(client.getQueryData(["staff", "memberships", 4, "without_card", 1])).toMatchObject({ count: 26 });
});

it("lists the page's members without a card and pages through the rest", () => {
  const setPage = vi.fn();
  const memberships = { data: { count: 30, next: "p2", previous: null, results: [member(5, "ada"), member(6, "bo")] },
    isLoading: false, isFetching: false, error: null, refetch: vi.fn() } as unknown as ReturnType<typeof useCardMemberships>;
  const Wrapper = wrap();
  render(<Wrapper><IssueRoster makerspaceId={4} memberships={memberships} cardedMembershipIds={[6]} page={1} setPage={setPage}
    names={{}} setNames={vi.fn()} /></Wrapper>);
  expect(screen.getByText("ada")).toBeVisible();
  expect(screen.queryByText("bo")).toBeNull();
  const pager = screen.getByRole("navigation", { name: "Pagination" });
  expect(pager).toHaveTextContent("Page 1 of 2");
  fireEvent.click(within(pager).getByRole("button", { name: "Next" }));
  expect(setPage).toHaveBeenCalledWith(2);
});
