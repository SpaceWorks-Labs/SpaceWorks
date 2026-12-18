import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { usePublicInventory } from "./usePublicInventory";
import { fetchPublicInventory } from "./api";

const { tenantRequest } = vi.hoisted(() => ({ tenantRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), tenantPublicRequest: tenantRequest }));

it("does not show the old space's result while loading another space", async () => {
  tenantRequest.mockImplementation((slug: string) => slug === "a"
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
  tenantRequest.mockResolvedValueOnce({ count: 0, results: [], next: null, previous: null });
  await fetchPublicInventory("a/b", 1, "");
  expect(tenantRequest.mock.calls.at(-1)?.[1]).toMatch(/^\/public\/a%2Fb\/inventory\//);
});
