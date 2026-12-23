import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { usePublicInventory } from "./usePublicInventory";
import { fetchPublicInventory } from "./api";

// The public catalogue list is read through `apiGet` (the slug travels in the path, not as a tenant credential).
const { apiGet } = vi.hoisted(() => ({ apiGet: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), apiGet }));

it("does not show the old space's result while loading another space", async () => {
  apiGet.mockImplementation((path: string) => path.startsWith("/public/a/")
    ? Promise.resolve({ count: 1, results: [{ id: 12 }], next: null, previous: null }) : new Promise(() => {}));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result, rerender } = renderHook(({ slug }) => usePublicInventory(slug, 1, ""), {
    wrapper, initialProps: { slug: "a" },
  });
  await waitFor(() => expect(result.current.data?.results).toEqual([{ id: 12 }]));
  rerender({ slug: "b" });
  expect(result.current.data).toBeUndefined();
});

it("keeps reserved characters in one public inventory path segment", async () => {
  apiGet.mockResolvedValueOnce({ count: 0, results: [], next: null, previous: null });
  await fetchPublicInventory("a/b", 1, "");
  expect(apiGet.mock.calls.at(-1)?.[0]).toMatch(/^\/public\/a%2Fb\/inventory\//);
});
