import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
const CONFIG = { configured: true, config: { api_key: "x", auth_domain: "x", project_id: "x", app_id: "x", messaging_sender_id: "x", vapid_public_key: "x" } };
const mocks = vi.hoisted(() => ({ begin: vi.fn(), dispose: vi.fn(), config: vi.fn() }));
vi.mock("../../../lib/api", () => ({ memberRequest: mocks.config }));
vi.mock("./firebaseBridge", () => ({ beginFirebaseBridge: mocks.begin, disableFirebaseForSpace: vi.fn() }));
vi.mock("./firebaseRegistration", () => ({ registerOwnFirebaseWorker: async () => ({ active: { scriptURL: "same" } }) }));
import { FirebaseBridgePage } from "./FirebaseBridgePage";
beforeEach(() => { mocks.config.mockReset(); mocks.config.mockResolvedValue(CONFIG); history.replaceState(null, "", "/firebase-alerts/setup?space=7"); });
const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><FirebaseBridgePage /></QueryClientProvider>);
it("shows web push switched off for the space (404) as unavailable, with no Retry", async () => {
  mocks.config.mockRejectedValue(Object.assign(new Error("Not found."), { status: 404 }));
  mount();
  expect(await screen.findByText("Browser notifications are unavailable for this space.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /retry/i })).not.toBeInTheDocument();
});
it("offers Retry for a server-side failure loading the config", async () => {
  mocks.config.mockRejectedValueOnce(Object.assign(new Error("Service unavailable."), { status: 503 }));
  mount();
  fireEvent.click(await screen.findByRole("button", { name: /retry/i }));
  expect(await screen.findByText("Enable notifications")).toBeInTheDocument();
});
it("disposes a handle that arrives after the setup page unmounts", async () => {
  let complete!: (value: { dispose: () => void }) => void; mocks.begin.mockReturnValue(new Promise(resolve => { complete = resolve; })); mocks.dispose.mockClear();
  history.replaceState(null, "", "/firebase-alerts/setup?space=7"); vi.stubGlobal("Notification", { requestPermission: async () => "granted" }); vi.stubGlobal("navigator", { serviceWorker: { controller: { scriptURL: "same" } } });
  try { const view = render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><FirebaseBridgePage /></QueryClientProvider>);
    fireEvent.click(await screen.findByText("Enable notifications")); await waitFor(() => expect(mocks.begin).toHaveBeenCalled()); view.unmount(); complete({ dispose: mocks.dispose }); await waitFor(() => expect(mocks.dispose).toHaveBeenCalledOnce());
  } finally { vi.unstubAllGlobals(); }
});

it("renders the standalone setup actions with the design-system controls", async () => {
  mount();
  expect(await screen.findByRole("button", { name: "Enable notifications" })).toHaveClass("desk-button-primary", "min-h-11");
  expect(screen.getByRole("button", { name: "Disable notifications for this space" })).toHaveClass("desk-button", "min-h-11");
  expect(screen.getByRole("main")).toContainElement(screen.getByRole("link", { name: "Return to your account" }));
});

it.each(["/firebase-alerts/setup", "/firebase-alerts/setup?space=7"])("names the page and offers the way back when it cannot work: %s (screens-08 F25)", async (url) => {
  history.replaceState(null, "", url);
  mocks.config.mockRejectedValue(Object.assign(new Error("Not found."), { status: 404 }));
  mount();
  expect(await screen.findByRole("heading", { name: "Browser notifications" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Back to your account" })).toHaveAttribute("href", "/member");
});

it("tells a blocked permission from an unsupported browser (screens-08 F25)", async () => {
  vi.stubGlobal("Notification", { requestPermission: async () => "denied" });
  vi.stubGlobal("navigator", { serviceWorker: { controller: null } });
  try {
    mount();
    fireEvent.click(await screen.findByText("Enable notifications"));
    expect(await screen.findByText(/Notifications are blocked for this site/)).toBeVisible();
    vi.stubGlobal("Notification", undefined);
    fireEvent.click(screen.getByText("Enable notifications"));
    expect(await screen.findByText(/This browser can't show notifications/)).toBeVisible();
  } finally { vi.unstubAllGlobals(); }
});

it("carries on enabling once after the reload it asked for (screens-08 F25)", async () => {
  sessionStorage.setItem("spaceworks.firebase.resume", "7");
  mocks.begin.mockReset().mockResolvedValue({ dispose: vi.fn() });
  vi.stubGlobal("Notification", { requestPermission: async () => "granted" });
  vi.stubGlobal("navigator", { serviceWorker: { controller: { scriptURL: "same" } } });
  try {
    mount();
    expect(await screen.findByText(/Browser notifications are ready/)).toBeVisible();
    expect(mocks.begin).toHaveBeenCalledOnce();
    expect(sessionStorage.getItem("spaceworks.firebase.resume")).toBeNull();
  } finally { vi.unstubAllGlobals(); }
});
