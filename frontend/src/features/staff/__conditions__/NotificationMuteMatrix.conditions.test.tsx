import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { NotificationMuteMatrix } from "../NotificationMuteMatrix";

// Decisions 1121-1123: recipient-by-event email mutes save each tick at once; a refusal puts it back and says why.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
vi.mock("../NotificationChannelPreferences", () => ({ NotificationChannelPreferences: () => null }));

const key = ["notification-rules", 7] as const;
const rules = (over: object = {}) => ({ catalog: [{ stream: "events", audience: "staff", targets: ["space_manager"], events: ["registration"] }], mutes: [],
  channels: [{ key: "email", label: "Email" }], features: [{ key: "events", label: "Events", events: ["registration"] }],
  preferences: [{ feature: "events", channel: "email", enabled: true, source: "default" }], ...over });
const never = () => new Promise(() => undefined);
function show(data = rules()) {
  staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PATCH" ? never() : data);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><NotificationMuteMatrix makerspaceId={7} /></QueryClientProvider>);
  return client;
}
beforeEach(() => { staffRequest.mockReset(); });

describe("recipient mutes (NotificationMuteMatrix)", () => {
  it("a tick shows as muted straight away, every tick is off while it saves, and it is sent once", async () => {
    const client = show();
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PATCH" ? never() : rules());
    fireEvent.click(await screen.findByRole("checkbox", { name: /^Mute Space managers:/ }));
    await waitFor(() => expect(client.getQueryData<ReturnType<typeof rules>>(key)?.mutes).toHaveLength(1));
    // screens-01b F26: same name in both states, and the box keeps the focus while it saves; a second press sends nothing.
    const box = screen.getByRole("checkbox", { name: /^Mute Space managers:/ });
    expect(box).toBeEnabled();
    expect(box).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(box);
    expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "PATCH")).toHaveLength(1);
  });
  it("a refused mute is put back and the server's sentence is shown", async () => {
    const client = show();
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "PATCH") throw apiError(403, { detail: "Only the Space Manager can change mutes." }); return rules(); });
    fireEvent.click(await screen.findByRole("checkbox", { name: /^Mute Space managers:/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the Space Manager can change mutes.");
    await waitFor(() => expect(client.getQueryData<ReturnType<typeof rules>>(key)?.mutes).toHaveLength(0));
  });
  it("while a feature's Email channel is off its mutes are read-only and say why", async () => {
    show(rules({ preferences: [{ feature: "events", channel: "email", enabled: false, source: "override" }] }));
    expect(await screen.findByText("Advanced mutes are read-only while this feature's Email channel is disabled.")).toBeVisible();
    expect(screen.getByRole("checkbox", { name: /^Mute Space managers:/ })).toBeDisabled();
  });
});
