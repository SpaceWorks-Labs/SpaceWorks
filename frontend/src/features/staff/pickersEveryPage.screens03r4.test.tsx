import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { useTargetOptions } from "./panels/machine/adapters/bindingTargets";
import type { TargetType } from "./panels/machine/adapters/adaptersApi";
import { useSubjectOptions } from "./repairs/subjectsApi";
import type { SubjectType } from "./repairs/repairsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const wrapper = ({ children }: { children: ReactNode }) =>
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider>;

/** Two pages, like the server's: the second only on `page=2`, and `next` is an absolute address. */
beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => new URL(path, "http://testserver").searchParams.get("page") === "2"
    ? { count: 2, next: null, previous: null, results: [{ id: 27, name: "On page two", label: "On page two", storage_location: "Shelf two" }] }
    : { count: 2, next: `http://testserver${path}&page=2`, previous: null, results: [{ id: 1, name: "On page one", label: "On page one", storage_location: "Shelf one" }] });
});

/** screens-03-r4 F4: a picker that was cut after its first page hid the row and said nothing. */
it.each<[TargetType, string]>([["space", "On page two"], ["box", "On page two"], ["item", "On page two"], ["storage_location", "Shelf two"]])(
  "offers a %s from the second page as a device target", async (type, label) => {
    const { result } = renderHook(() => useTargetOptions(4, type), { wrapper });
    await waitFor(() => expect(result.current.options.map(option => option.label)).toContain(label));
    expect(result.current.options).toHaveLength(2);
  });

it.each<[SubjectType]>([["inventory_product"], ["bookable_space"]])("offers a %s from the second page as a repair subject", async type => {
  const { result } = renderHook(() => useSubjectOptions(4, type), { wrapper });
  await waitFor(() => expect(result.current.options.map(option => option.label)).toEqual(["On page one", "On page two"]));
});
