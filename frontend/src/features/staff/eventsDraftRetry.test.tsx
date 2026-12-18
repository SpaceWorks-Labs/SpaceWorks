import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { useCreateEvent, type EventCreatePayload } from "./eventsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), staffRequest }));

it("reuses the submit key after an uncertain response and renews it after success", async () => {
  staffRequest.mockReset().mockRejectedValueOnce(new TypeError("Connection lost"))
    .mockResolvedValue({ id: 10 });
  const client = new QueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useCreateEvent(7), { wrapper });
  const payload = { title: "Workshop" } as EventCreatePayload;
  await act(async () => { await expect(result.current.mutateAsync(payload)).rejects.toThrow("Connection lost"); });
  await act(async () => { await result.current.mutateAsync(payload); });
  await act(async () => { await result.current.mutateAsync(payload); });

  const keys = staffRequest.mock.calls.map(([, options]) => options.headers["Idempotency-Key"]);
  expect(keys[0]).toMatch(/^[0-9a-f-]{36}$/);
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).not.toBe(keys[0]);
});
