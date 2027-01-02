import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import type { PaginatedResponse } from "../../types/inventory";
import type { PublicBookableSpace } from "./publicBookingsApi";
import { usePublicSpaces } from "./publicBookingsApi";

const { publicRequest } = vi.hoisted(() => ({ publicRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), tenantPublicRequest: publicRequest }));

const space = (n: number) => ({ public_token: `t${n}`, name: `Room ${n}` }) as PublicBookableSpace;
const page = (from: number, to: number, next: string | null): PaginatedResponse<PublicBookableSpace> =>
  ({ count: 30, next, previous: null, results: Array.from({ length: to - from }, (_, i) => space(from + i)) });

/** line-web-02-r2 F8 (P1-F14, decision 2063): the public space list reads the standard envelope and follows `next`. */
it("follows the envelope's next link to page 2 and stops when next is null", async () => {
  publicRequest.mockImplementation((_slug: string, path: string) =>
    Promise.resolve(path.endsWith("?page=2") ? page(24, 30, null) : page(0, 24, "https://x.test/api/v1/public/lab/spaces/?page=2")));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => usePublicSpaces("lab"), { wrapper });
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  expect(publicRequest.mock.calls.map(([, path]) => path)).toEqual(["/public/lab/spaces/", "/public/lab/spaces/?page=2"]);
  expect(result.current.data).toHaveLength(30);
  expect(result.current.data?.at(-1)?.name).toBe("Room 29");
});
