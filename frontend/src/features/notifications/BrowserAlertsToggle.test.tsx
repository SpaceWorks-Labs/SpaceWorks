import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const staffRequest = vi.fn();
vi.mock("../../lib/api", async (importOriginal) => ({ ...(await importOriginal<object>()), staffRequest: (...args: unknown[]) => staffRequest(...args) }));

import { BrowserAlertsToggle } from "./BrowserAlertsToggle";

describe("BrowserAlertsToggle", () => {
  beforeEach(() => {
    vi.stubGlobal("PushManager", function PushManager() {});
    vi.stubGlobal("Notification", function Notification() {});
    Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: { getRegistration: vi.fn(async () => undefined) } });
  });
  afterEach(() => { vi.unstubAllGlobals(); staffRequest.mockReset(); });

  it("does not ask for the per-space state when the deployment has no push key", async () => {
    staffRequest.mockResolvedValue({ configured: false, public_key: "" });
    const { container } = render(<BrowserAlertsToggle makerspaceId={4} />);
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/notifications/browser-alerts/key"));
    expect(staffRequest).not.toHaveBeenCalledWith("/notifications/browser-alerts/4");
    expect(container.textContent).toBe("");
  });

  it("reads the per-space state once a key is configured", async () => {
    staffRequest.mockImplementation(async (path: string) => path.endsWith("/key")
      ? { configured: true, public_key: "BPublic" } : { subscribed_browsers: 0 });
    render(<BrowserAlertsToggle makerspaceId={4} />);
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/notifications/browser-alerts/4"));
  });
});

it("revokes only the current space's subscription", async () => {
  vi.stubGlobal("PushManager", function PushManager() {});
  vi.stubGlobal("Notification", function Notification() {});
  const unsubscribe = vi.fn();
  const existing = { endpoint: "https://push.example.test/browser", unsubscribe };
  const registration = { pushManager: { getSubscription: vi.fn(async () => existing) } };
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: {
    getRegistration: vi.fn(async () => registration), register: vi.fn(async () => registration),
  } });
  staffRequest.mockImplementation(async (path: string) => path.endsWith("/key")
    ? { configured: true, public_key: "BPublic" } : { subscribed_browsers: 1 });
  try {
    render(<BrowserAlertsToggle makerspaceId={4} />);
    fireEvent.click(await screen.findByRole("button", { name: "Turn off" }));
    expect(await screen.findByText("Browser notifications are off for this space.")).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith("/notifications/browser-alerts/4", {
      method: "DELETE", body: JSON.stringify({ endpoint: existing.endpoint }),
    });
    expect(unsubscribe).not.toHaveBeenCalled();
  } finally { vi.unstubAllGlobals(); staffRequest.mockReset(); }
});

// line-web-03-r2 F4: the browser's own push subscription is released only when the server reports that no
// space uses its endpoint any more; `true` or an absent field (today's server) keeps it.
it.each([
  [false, true],
  [true, false],
  [undefined, false],
])("on DELETE endpoint_in_use=%s calls PushSubscription.unsubscribe: %s", async (inUse, expected) => {
  vi.stubGlobal("PushManager", function PushManager() {});
  vi.stubGlobal("Notification", function Notification() {});
  const unsubscribe = vi.fn(async () => true);
  const existing = { endpoint: "https://push.example.test/browser", unsubscribe };
  const registration = { pushManager: { getSubscription: vi.fn(async () => existing) } };
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: {
    getRegistration: vi.fn(async () => registration), register: vi.fn(async () => registration),
  } });
  staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (path.endsWith("/key")) return { configured: true, public_key: "BPublic" };
    if (init?.method === "DELETE") return inUse === undefined ? { subscribed_browsers: 0 } : { subscribed_browsers: 0, endpoint_in_use: inUse };
    return { subscribed_browsers: 1 };
  });
  try {
    render(<BrowserAlertsToggle makerspaceId={4} />);
    fireEvent.click(await screen.findByRole("button", { name: "Turn off" }));
    expect(await screen.findByText("Browser notifications are off for this space.")).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith("/notifications/browser-alerts/4", {
      method: "DELETE", body: JSON.stringify({ endpoint: existing.endpoint }),
    });
    if (expected) expect(unsubscribe).toHaveBeenCalledTimes(1);
    else expect(unsubscribe).not.toHaveBeenCalled();
  } finally { vi.unstubAllGlobals(); staffRequest.mockReset(); }
});
