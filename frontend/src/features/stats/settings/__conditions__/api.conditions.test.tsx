import { publicStatsSettingsKey, useSavePublicStatsSettings } from "../api";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { PropsWithChildren } from "react";
import { apiError } from "../../../../lib/api/errors";

const { staffRequest, memberRequest, publicV1Request } = vi.hoisted(() => ({
  staffRequest: vi.fn(), memberRequest: vi.fn(), publicV1Request: vi.fn(),
}));
vi.mock("../../../../lib/api", async original => ({ ...await original<object>(), staffRequest, memberRequest, publicV1Request }));
beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); publicV1Request.mockReset(); });

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { client, invalidate, wrapper };
}


const path = "/admin/makerspace/7/public-stats-settings";

it("patches only the selected settings, adopts the response and refreshes stats readers", async () => {
  const { client, wrapper, invalidate } = setup();
  const { result } = renderHook(() => useSavePublicStatsSettings(7), { wrapper });
  const saved = { settings: { enabled: false, period: "fy" } };
  staffRequest.mockResolvedValue(saved);
  await result.current.mutateAsync({ enabled: false, period: "fy" });
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path, { method: "PATCH", body: '{"enabled":false,"period":"fy"}' });
  expect(client.getQueryData(publicStatsSettingsKey(7))).toEqual(saved);
  for (const queryKey of [["makerspace-settings", 7], ["makerspaces"], ["staff", "makerspaces"], ["public-stats"], ["tenant-bootstrap"]]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey });
  }
});

it.each([
  [403, "permission_denied", { detail: "You do not have permission to perform this action." }, "You do not have permission to perform this action."],
  [404, "not_found", { detail: "Not found." }, "This item doesn't exist or you can't access it."],
  [400, undefined, { sections: ["Each key may appear once."] }, "Each key may appear once."],
  [503, "unavailable", { detail: "Settings are unavailable." }, "Settings are unavailable."],
] as const)("retains the saved stats settings on %s %s", async (status, code, body, message) => {
  const { client, wrapper, invalidate } = setup();
  const previous = { settings: { enabled: true } };
  client.setQueryData(publicStatsSettingsKey(7), previous);
  const { result } = renderHook(() => useSavePublicStatsSettings(7), { wrapper });
  staffRequest.mockRejectedValue(apiError(status, { ...body, code }));
  await expect(result.current.mutateAsync({ enabled: false })).rejects.toMatchObject({ status, code, message });
  expect(client.getQueryData(publicStatsSettingsKey(7))).toEqual(previous);
  expect(invalidate).not.toHaveBeenCalled();
});
