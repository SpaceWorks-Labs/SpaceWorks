import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api";
import { useInviteLink, usePublicPlans } from "./joinPlansApi";
import { usePublicUnits } from "./joinUnitsApi";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), tenantPublicRequest: request }));

function wrapper() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

it("does not carry resolved membership units across spaces", async () => {
  request.mockImplementation((slug: string) => slug === "a"
    ? Promise.resolve({ units: [{ code: "A" }], selected: null, plan_ids: null, levels: [] }) : new Promise(() => {}));
  const { result, rerender } = renderHook(({ slug }) => usePublicUnits(slug, ""), { wrapper: wrapper(), initialProps: { slug: "a" } });
  await waitFor(() => expect(result.current.data?.units).toEqual([{ code: "A" }]));
  rerender({ slug: "b" });
  expect(result.current.data).toBeUndefined();
});

it("keeps an outage distinct from a missing invite, plan list or unit list", async () => {
  request.mockRejectedValue(new StructuredApiError(503, { code: "service_unavailable" }));
  const { result } = renderHook(() => [useInviteLink("a", "invite"), usePublicPlans("a"), usePublicUnits("a", "")], { wrapper: wrapper() });
  await waitFor(() => {
    for (const query of result.current) {
      expect(query.isError).toBe(true);
      expect(query.error).toMatchObject({ status: 503, code: "service_unavailable" });
    }
  });
});
