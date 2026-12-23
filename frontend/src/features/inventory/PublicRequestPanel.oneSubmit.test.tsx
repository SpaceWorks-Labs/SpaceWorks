import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { PublicRequestPanel } from "./PublicRequestPanel";

// Screens-09 F6: the panel has one submit button, and it never drops the event, booking or kit that was picked.
const mock = vi.hoisted(() => ({ member: vi.fn(), submit: vi.fn() }));
vi.mock("./useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "1" }) }));
vi.mock("../../lib/api/sessionTokens", () => ({ hasSessionIdentity: () => true, getSessionOwner: () => "1" }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: mock.member }));
vi.mock("./api", () => ({ submitPublicRequest: mock.submit, requestContactCode: vi.fn() }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("./PublicToolScanPanel", () => ({ PublicToolScanPanel: () => null }));

const contextualBodies = () => mock.member.mock.calls.filter(([path]) => String(path).endsWith("/requests/contextual")).map(([, init]) => JSON.parse(init.body));

async function open(slug: string) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PublicRequestPanel items={[{ productId: 4, name: "Drill", quantity: 1 }]} makerspaceSlug={slug} makerspaceId={7} modules={["events"]} onClear={vi.fn()} /></QueryClientProvider>);
  await screen.findByRole("option", { name: "Workshop" });
  await screen.findByRole("button", { name: "Solder kit" });
  fireEvent.change(screen.getByLabelText("Request purpose"), { target: { value: "Build" } });
}

beforeEach(() => {
  mock.submit.mockReset().mockResolvedValue({});
  mock.member.mockReset().mockImplementation((path: string) => {
    if (path === "/auth/me") return Promise.resolve({ id: 1 });
    if (path.includes("event-history")) return Promise.resolve({ registrations: [{ registration_id: 3, status: "registered", event: { title: "Workshop" } }] });
    if (path.includes("equipment-kits")) return Promise.resolve({ results: [{ id: 9, name: "Solder kit", version: 2, lines: [] }], next: null, previous: null });
    return Promise.resolve({ kind: "request", public_token: "token", status: "pending_approval", replayed: false });
  });
});

it("sends the chosen event with the panel's only submit button", async () => {
  await open("one-submit-event");
  expect(screen.getAllByRole("button", { name: /submit/i })).toHaveLength(1);
  fireEvent.change(screen.getByLabelText("Your event"), { target: { value: "3" } });
  fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
  await waitFor(() => expect(contextualBodies()).toHaveLength(1));
  expect(contextualBodies()[0]).toMatchObject({ event_registration_id: 3, items: [{ product_id: 4, quantity: 1 }] });
  expect(mock.submit).not.toHaveBeenCalled();
  await waitFor(() => expect(screen.getByLabelText("Your event")).toHaveValue(""));
});

it("sends the chosen kit and says it replaces the selected items", async () => {
  await open("one-submit-kit");
  fireEvent.click(screen.getByRole("button", { name: "Solder kit" }));
  expect(screen.getByText("Your request will be for this kit, not for the items you selected.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
  await waitFor(() => expect(contextualBodies()).toHaveLength(1));
  expect(contextualBodies()[0]).toMatchObject({ kit: { id: 9, version: 2 } });
  expect(contextualBodies()[0].items).toBeUndefined();
});

it("sends an ordinary request when nothing is linked", async () => {
  await open("one-submit-plain");
  fireEvent.click(screen.getByRole("button", { name: "Submit request" }));
  await waitFor(() => expect(mock.submit).toHaveBeenCalledTimes(1));
  expect(contextualBodies()).toHaveLength(0);
});
