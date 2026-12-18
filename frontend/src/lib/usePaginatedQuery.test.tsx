import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "./api";
import { usePaginatedQuery } from "./usePaginatedQuery";

vi.mock("./api", () => ({ staffRequest: vi.fn() }));

it("keeps placeholder rows during paging only within the same collection", async () => {
  const oldRows = [{ id: 1 }];
  vi.mocked(staffRequest).mockImplementation(async url => {
    if (url === "/admin/first?page=1&page_size=24") return { count: 25, results: oldRows };
    return new Promise(() => undefined);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result, rerender } = renderHook(({ path, page }) => usePaginatedQuery<{ id: number }>({ key: ["examples"], path, page }),
    { wrapper, initialProps: { path: "/admin/first", page: 1 } });
  await waitFor(() => expect(result.current.results).toEqual(oldRows));
  rerender({ path: "/admin/first", page: 2 });
  expect(result.current.results).toEqual(oldRows);
  expect(result.current.isPlaceholderData).toBe(true);
  rerender({ path: "/admin/second", page: 1 });
  expect(result.current.results).toEqual([]);
  expect(result.current.isPlaceholderData).toBe(false);
});
