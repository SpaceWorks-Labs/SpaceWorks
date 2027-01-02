/** screens-02b-r4 F7: the microphone and the camera end when nobody holds the button or looks at the screen. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AdapterWatch } from "./AdapterWatch";
import { AudioLive } from "./AudioControls";
import type { AdapterSummary } from "./adaptersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const view = (ui: ReactNode) => <QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>;
const track = () => ({ current: { enabled: false } as MediaStreamTrack });
const talks = () => staffRequest.mock.calls.filter(([path]) => String(path).endsWith("/talk")).map(([, init]) => JSON.parse(String(init.body)).active);
const button = () => screen.getByRole("button", { name: /Hold to talk|Talking/ });
const live = (mic: ReturnType<typeof track>) => view(<AudioLive watchId="w1" talk muted onMute={vi.fn()} mic={mic} />);

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); vi.stubGlobal("RTCPeerConnection", undefined); });

describe("push to talk", () => {
  const hold = async (mic: ReturnType<typeof track>) => {
    const shown = render(live(mic));
    fireEvent.keyDown(button(), { key: " " });
    await waitFor(() => expect(talks()).toEqual([true]));
    expect(mic.current.enabled).toBe(true);
    return shown;
  };

  it.each([
    ["the window loses the focus", () => { fireEvent.blur(window); }],
    ["the page is hidden", () => { vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden"); fireEvent(document, new Event("visibilitychange")); vi.restoreAllMocks(); staffRequest.mockResolvedValue({}); }],
    ["the page is closed", () => { fireEvent(window, new Event("pagehide")); }],
  ])("ends when %s", async (_name, leave) => {
    const mic = track(); await hold(mic);
    act(() => leave());
    expect(mic.current.enabled).toBe(false);
    await waitFor(() => expect(talks().at(-1)).toBe(false));
  });

  it("ends when the screen is left while the button is held", async () => {
    const mic = track(); const shown = await hold(mic);
    shown.unmount();
    expect(mic.current.enabled).toBe(false);
    await waitFor(() => expect(talks()).toEqual([true, false]));
  });

  it("sends the release after the press has been answered, never before it", async () => {
    let answer!: () => void;
    staffRequest.mockImplementationOnce(() => new Promise(resolve => { answer = () => resolve({}); }));
    const mic = track();
    render(live(mic));
    fireEvent.pointerDown(button());
    await waitFor(() => expect(talks()).toEqual([true]));
    fireEvent.pointerUp(button());
    expect(mic.current.enabled).toBe(false);
    await act(async () => undefined);
    expect(talks()).toEqual([true]);
    await act(async () => { answer(); });
    await waitFor(() => expect(talks()).toEqual([true, false]));
  });
});

describe("an open watch", () => {
  const adapter = { id: "a1", name: "Bridge", status: "active", capabilities: [], bindings: [
    { id: "cam", target_type: "door", machine_id: null, target_id: "front", external_ref: "", capabilities: ["media.snapshot"], enabled: true, status: null }] } as unknown as AdapterSummary;
  const row = () => ({ id: "w1", binding: "cam", status: "active", expires_at: new Date(Date.now() + 280_000).toISOString(), created_at: new Date().toISOString(), ended_at: null });
  const ends = () => staffRequest.mock.calls.filter(([path, init]) => path === "/admin/adapter-watches/w1" && init?.method === "DELETE");
  const start = async (opened: Promise<unknown>) => {
    staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === "/admin/adapter-bindings/cam/watch") return opened;
      if (init?.method === "DELETE") return { ...row(), ended_at: new Date().toISOString() };
      return path.includes("/signal") ? { signals: [], ice_servers: [] } : { content_type: null, data: null };
    });
    const shown = render(view(<AdapterWatch makerspaceId={1} adapter={adapter} recordingEnabled={false} />));
    fireEvent.click(screen.getByRole("button", { name: "Start watching" }));
    await act(async () => undefined);
    return shown;
  };

  it("ends when its screen is left", async () => {
    const shown = await start(Promise.resolve(row()));
    await screen.findByRole("button", { name: "Stop watching" });
    shown.unmount();
    expect(ends()).toHaveLength(1);
  });

  it("ends in a request that outlives the page when the browser is closed", async () => {
    await start(Promise.resolve(row()));
    await screen.findByRole("button", { name: "Stop watching" });
    fireEvent(window, new Event("pagehide"));
    expect(ends()[0][1]).toMatchObject({ keepalive: true });
  });

  it("ends when it opens only after the screen was left", async () => {
    let open!: () => void;
    const shown = await start(new Promise(resolve => { open = () => resolve(row()); }));
    shown.unmount();
    expect(ends()).toHaveLength(0);
    await act(async () => { open(); });
    await waitFor(() => expect(ends()).toHaveLength(1));
  });

  it("was stopped by hand: leaving sends nothing more", async () => {
    const shown = await start(Promise.resolve(row()));
    fireEvent.click(await screen.findByRole("button", { name: "Stop watching" }));
    await screen.findByText("The last watch has ended.");
    shown.unmount();
    expect(ends()).toHaveLength(1);
  });
});
