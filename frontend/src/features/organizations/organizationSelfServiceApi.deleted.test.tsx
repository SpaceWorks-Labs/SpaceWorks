/** screens-02a-r2 F10: a deleted organization leaves the lists on screen at once, before anything is read again. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { expect, it, vi } from "vitest";
import { useDeleteOrganization } from "./organizationSelfServiceApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), staffRequest }));
vi.mock("./refreshOrganizationAuthority", () => ({ refreshOrganizationAuthority: () => Promise.resolve() }));

it("drops the deleted organization from the loaded page and its count, and leaves other pages alone", async () => {
  staffRequest.mockResolvedValue(undefined);
  const client = new QueryClient();
  const page = ["organizations", "list", { page: 1 }];
  const other = ["organizations", "list", { page: 2 }];
  client.setQueryData(page, { count: 3, results: [{ id: 3, name: "Guild" }, { id: 4, name: "School" }] });
  client.setQueryData(other, { count: 3, results: [{ id: 5, name: "Club" }] });
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useDeleteOrganization(3), { wrapper });
  await act(() => result.current.mutateAsync());
  expect(client.getQueryData(page)).toEqual({ count: 2, results: [{ id: 4, name: "School" }] });
  expect(client.getQueryData(other)).toEqual({ count: 3, results: [{ id: 5, name: "Club" }] });
});
