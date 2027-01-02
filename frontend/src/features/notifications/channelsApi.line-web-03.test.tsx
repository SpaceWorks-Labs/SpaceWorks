import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

// line-web-03-r2 F9: a Mattermost/Discord save with credentials is ONE request that asks the server to
// verify and install in the same transaction; other channels keep their plain PATCH.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest, memberRequest: vi.fn(), getAccessToken: () => null }));

import { useSaveChannel, type ChannelKey } from "./channelsApi";

function save(channel: ChannelKey) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return renderHook(() => useSaveChannel(5, channel), {
    wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>,
  }).result;
}

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ channel: "discord", generation: 2 }); });

it.each(["discord", "mattermost"] as const)("saves %s credentials and installation in one request", async channel => {
  const result = save(channel);
  await act(() => result.current.mutateAsync({ enabled: true, credentials: { bot_token: "bot" } }));
  expect(staffRequest).toHaveBeenCalledTimes(1);
  const [path, init] = staffRequest.mock.calls[0];
  expect(path).toBe(`/integrations/makerspace/5/channels/${channel}`);
  expect(init.method).toBe("PATCH");
  expect(JSON.parse(init.body)).toEqual({ enabled: true, credentials: { bot_token: "bot" }, install: true });
});

it("keeps a settings-only or other-channel save a plain PATCH", async () => {
  const discord = save("discord");
  const telegram = save("telegram");
  await act(() => discord.current.mutateAsync({ enabled: false }));
  await act(() => telegram.current.mutateAsync({ credentials: { bot_token: "bot" } }));
  expect(staffRequest.mock.calls.map(([, init]) => JSON.parse(init.body))).toEqual([
    { enabled: false }, { credentials: { bot_token: "bot" } }]);
});
