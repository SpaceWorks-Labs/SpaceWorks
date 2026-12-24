import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { memberRequest, staffRequest } from "../../lib/api";
import { expectNoA11yViolations } from "../../test/axe";
import { MemberNotifications } from "./MemberNotifications";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn(), staffRequest: vi.fn() }));
vi.mock("../../lib/useLiveUpdates", () => ({ useLiveUpdates: vi.fn() }));
vi.mock("./PersonalInbox", () => ({ PersonalInbox: () => null }));

const subscription = { endpoint: "https://push.example.test/browser", toJSON: () => ({ endpoint: "https://push.example.test/browser" }) };
const show = (features: string[]) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/member/inbox"]}>
  <MemberNotifications makerspaceId={8} features={features} /></MemoryRouter></QueryClientProvider>);

beforeEach(() => {
  vi.stubGlobal("PushManager", function PushManager() {});
  vi.stubGlobal("Notification", Object.assign(function Notification() {}, { requestPermission: vi.fn(async () => "granted") }));
  const registration = { pushManager: { getSubscription: vi.fn(async () => null), subscribe: vi.fn(async () => subscription) } };
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: {
    getRegistration: vi.fn(async () => undefined), register: vi.fn(async () => registration) } });
  vi.mocked(memberRequest).mockReset().mockImplementation(async (path: string) => path.endsWith("/key")
    ? { configured: true, public_key: "AAAA" } : { subscribed_browsers: 0 });
  vi.mocked(staffRequest).mockReset();
});
afterEach(() => { vi.unstubAllGlobals(); });

// Decision 2263e: members get the switch staff have, with the member's own session.
it("lets a member turn on notifications in this browser", async () => {
  const { container } = show(["notifications.member_inbox", "notifications.web_push"]);
  fireEvent.click(await screen.findByRole("button", { name: "Turn on" }));
  expect(await screen.findByText("Browser notifications: on in this browser")).toBeVisible();
  expect(memberRequest).toHaveBeenCalledWith("/notifications/browser-alerts/8", { method: "POST", body: JSON.stringify(subscription.toJSON()) });
  expect(staffRequest).not.toHaveBeenCalled();
  await expectNoA11yViolations(container);
});

it.each([[["notifications.member_inbox"]], [["notifications.web_push"]]])("has no switch without both the inbox and browser push", (features) => {
  show(features);
  expect(screen.queryByText(/Browser notifications/)).toBeNull();
  expect(vi.mocked(memberRequest).mock.calls.some(([path]) => String(path).includes("browser-alerts/key"))).toBe(false);
});
