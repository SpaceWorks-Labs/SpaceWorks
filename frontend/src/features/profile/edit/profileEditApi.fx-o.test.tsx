import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { usePatchProfile } from "./profileEditApi";

vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn().mockResolvedValue({ bio: "New biography" }),
}));

it("invalidates all cached public profile payloads after saving a bio", async () => {
  const client = new QueryClient();
  const key = ["public-profile", "maker"];
  client.setQueryData(key, { bio: "Old biography" });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(usePatchProfile, { wrapper });
  await act(async () => { await result.current.mutateAsync({ bio: "New biography" }); });
  expect(client.getQueryState(key)?.isInvalidated).toBe(true);
});
