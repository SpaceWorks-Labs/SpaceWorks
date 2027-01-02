import { QueryClient, QueryClientProvider, useMutation, useQueryClient } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "./api/errors";
import { staffRequest } from "./api";
import { MemoryRouter, useLocation, useNavigate } from "react-router-dom";
import { usePaginatedQuery } from "./usePaginatedQuery";
import { useUrlListState } from "./useUrlListState";

vi.mock("./api", () => ({ staffRequest: vi.fn() }));

const pageOf = (url: string) => Number(new URL(url, "http://x").searchParams.get("page"));
const makeWrapper = () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
};
const missing = () => new StructuredApiError(404, { detail: "Invalid page.", code: "not_found" });

beforeEach(() => { vi.mocked(staffRequest).mockReset(); }); // braces: a returned mock would run as cleanup

function useList() {
  const client = useQueryClient();
  const list = usePaginatedQuery<{ id: number }>({ key: ["rows"], path: "/admin/rows" });
  const archive = useMutation({ mutationFn: async () => undefined, onSuccess: () => client.invalidateQueries({ queryKey: ["rows"] }) });
  return { list, archive };
}

it("goes back a page when the last row of page 2 is removed", async () => {
  let removed = false;
  vi.mocked(staffRequest).mockImplementation(async url => {
    if (pageOf(url) === 1) return { count: removed ? 24 : 25, next: null, previous: null, results: [{ id: 1 }] };
    if (removed) throw missing();
    return { count: 25, next: null, previous: "/1", results: [{ id: 25 }] };
  });
  const errors: unknown[] = [];
  const { result } = renderHook(() => { const value = useList(); errors.push(value.list.error); return value; }, { wrapper: makeWrapper() });
  await waitFor(() => expect(result.current.list.results).toEqual([{ id: 1 }]));
  act(() => result.current.list.setPage(2));
  await waitFor(() => expect(result.current.list.results).toEqual([{ id: 25 }]));
  removed = true;
  act(() => result.current.archive.mutate());
  await waitFor(() => expect(result.current.list.page).toBe(1));
  await waitFor(() => expect(result.current.list.results).toEqual([{ id: 1 }]));
  expect(errors.every(error => error === null)).toBe(true);
});

it("a stale link far past the end reaches page 1 after two missed pages, not one by one", async () => {
  vi.mocked(staffRequest).mockImplementation(async url => {
    if (pageOf(url) > 1) throw missing();
    return { count: 1, next: null, previous: null, results: [{ id: 1 }] };
  });
  const { result } = renderHook(() => useList(), { wrapper: makeWrapper() });
  act(() => result.current.list.setPage(40));
  await waitFor(() => expect(result.current.list.page).toBe(1));
  const asked = vi.mocked(staffRequest).mock.calls.map(([url]) => pageOf(url));
  expect(asked.filter(page => page > 1)).toEqual([40, 39]);
});

it.each([
  ["a server failure", new StructuredApiError(500, {})],
  ["a switched-off module", new StructuredApiError(404, { code: "module_disabled" })],
])("stays on the page and shows the error for %s", async (_name, failure) => {
  vi.mocked(staffRequest).mockImplementation(async url => {
    if (pageOf(url) === 2) throw failure;
    return { count: 25, next: "/2", previous: null, results: [{ id: 1 }] };
  });
  const { result } = renderHook(() => useList(), { wrapper: makeWrapper() });
  act(() => result.current.list.setPage(2));
  await waitFor(() => expect(result.current.list.error).toBe(failure));
  expect(result.current.list.page).toBe(2);
});

it("with the page in the URL, Back does not return to the page that is gone", async () => {
  vi.mocked(staffRequest).mockImplementation(async url => {
    if (pageOf(url) > 1) throw missing();
    return { count: 1, next: null, previous: null, results: [{ id: 1 }] };
  });
  const Data = makeWrapper();
  const { result } = renderHook(() => {
    const list = useUrlListState({ requestPage: "1" });
    const rows = usePaginatedQuery<{ id: number }>({ key: ["rows"], path: "/admin/rows", page: Number(list.values.requestPage),
      onPageChange: page => list.setPage(page, "requestPage"), onPageGone: page => list.replacePage(page, "requestPage") });
    return { rows, navigate: useNavigate(), location: useLocation() };
  }, { wrapper: ({ children }: { children: ReactNode }) => <MemoryRouter initialEntries={["/before", "/list?requestPage=2"]} initialIndex={1}><Data>{children}</Data></MemoryRouter> });
  await waitFor(() => expect(result.current.rows.results).toEqual([{ id: 1 }]));
  expect(result.current.location.search).toBe("");
  act(() => result.current.navigate(-1));
  await waitFor(() => expect(result.current.location.pathname).toBe("/before"));
});
