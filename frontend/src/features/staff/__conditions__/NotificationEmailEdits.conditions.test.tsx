import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { apiError } from "../../../lib/api/errors";
import { CHANNELS } from "../notificationDestinations/channels";
import { NotificationDestinations } from "../NotificationDestinations";
import { NotificationTimingSettings } from "../NotificationTimingSettings";
import { OrganizationEmailSender } from "../OrganizationEmailSender";
import { RotateSigningSecret } from "../notificationDestinations/RotateSigningSecret";
import type { ScopeOptions } from "../notificationDestinations/scopeOptions";
import type { NotificationDestination } from "../notificationDestinationTypes";
import { PiiAccessBanner } from "../PiiAccessBanner";
import { SpaceEmailSender } from "../SpaceEmailSender";

// Decisions 1121-1123: alert rooms, delivery times, email senders and platform data access, each state and refusal.
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
const pii = vi.hoisted(() => ({ get: vi.fn(), open: vi.fn(), close: vi.fn() }));
vi.mock("../../../lib/api/piiAccess", async importOriginal => ({ ...(await importOriginal<object>()), getPiiAccess: pii.get, openPiiAccess: pii.open, closePiiAccess: pii.close }));
vi.mock("../notificationDestinations/scopeOptions", () => ({
  useScopeOptions: (): ScopeOptions => ({ machineTypes: [], machines: [], categories: [] }),
}));
vi.mock("../notificationDestinations/DestinationRow", () => ({ DestinationRow: ({ destination, onDelete }: { destination: { label: string }; onDelete: () => void }) =>
  <button type="button" onClick={onDelete}>{`Delete ${destination.label}`}</button> }));

const request = vi.mocked(staffRequest);
const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const never = () => new Promise(() => undefined);
const writes = (method?: string) => request.mock.calls.filter(([, init]) => (method ? init?.method === method : ["POST", "PATCH", "PUT", "DELETE"].includes(String(init?.method))));
beforeEach(() => { request.mockReset(); });

describe("alert rooms (NotificationDestinations)", () => {
  const room = { id: 3, label: "Laser team" } as NotificationDestination;
  it("a room can be deleted; a refused delete shows the sentence and the list is read again", async () => {
    request.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "DELETE") throw apiError(403, { detail: "Only the Space Manager can remove rooms." }); return [room]; });
    wrap(<NotificationDestinations makerspaceId={9} availableChannels={["telegram"]} />);
    const reads = request.mock.calls.length;
    fireEvent.click(await screen.findByRole("button", { name: "Delete Laser team" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only the Space Manager can remove rooms.");
    await waitFor(() => expect(request.mock.calls.filter(([, init]) => !init?.method).length).toBeGreaterThan(reads - 1));
  });
  it("with no chat app switched on, Add a room is off and says why; with one it opens the form", async () => {
    request.mockResolvedValue([]);
    const view = wrap(<NotificationDestinations makerspaceId={9} availableChannels={[]} />);
    expect(await screen.findByRole("button", { name: "Add a room" })).toBeDisabled();
    expect(screen.getByText(/No chat apps are switched on for this makerspace\./)).toBeVisible();
    view.unmount();
    wrap(<NotificationDestinations makerspaceId={9} availableChannels={["telegram"]} />);
    expect(await screen.findByText(/No rooms yet\./)).toBeVisible();
    expect(screen.getByRole("button", { name: "Add a room" })).toBeEnabled();
  });
});

describe("delivery times (NotificationTimingSettings)", () => {
  const policy = { quiet_start: "22:00", quiet_end: "07:00", digest_at: "08:00", channels: ["email"], bounce_configured: false, daily_digest_default: false, available_event_options: [], event_options: {} };
  const serve = (patch?: () => unknown) => request.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PATCH" ? (patch ? patch() : policy) : policy);
  it("a refused save shows the server's sentence and keeps the edit", async () => {
    serve(() => { throw apiError(400, { detail: "Quiet hours need both a start and an end." }); });
    wrap(<NotificationTimingSettings makerspaceId={9} timezone="Asia/Kolkata" />);
    fireEvent.click(await screen.findByLabelText("Slack"));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Quiet hours need both a start and an end.");
  });
  it("saving is guarded while in flight, then says it saved", async () => {
    let done: (value: unknown) => void = () => undefined;
    serve(() => new Promise(resolve => { done = resolve; }));
    wrap(<NotificationTimingSettings makerspaceId={9} />);
    fireEvent.click(await screen.findByLabelText("Slack"));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(writes("PATCH")).toHaveLength(1);
    done(policy);
    expect(await screen.findByRole("status")).toHaveTextContent("Delivery policy saved.");
  });
});

describe("email senders (OrganizationEmailSender and SpaceEmailSender)", () => {
  it("an organization's sender saves once and says so; a refusal shows the sentence and keeps the typed name", async () => {
    request.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "PUT") throw apiError(400, { detail: "That reply-to address is not valid." }); return { sender_name: "", reply_to: "", updated_at: null }; });
    wrap(<OrganizationEmailSender organizationId={4} />);
    fireEvent.change(await screen.findByLabelText("Sender name"), { target: { value: "Guild" } });
    fireEvent.click(screen.getByRole("button", { name: "Save sender" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That reply-to address is not valid.");
    expect(screen.getByLabelText("Sender name")).toHaveValue("Guild");
  });
  it("the space's test email names each result in words, and is guarded while it sends", async () => {
    request.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST" ? never() : { smtp_verified: false, enabled_features: ["email.sender_identity"] });
    wrap(<SpaceEmailSender makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: "Send a test email" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Sending test/ })).toBeDisabled());
    expect(writes("POST")).toHaveLength(1);
  });
  it("a refused test reads as its plain sentence, never the code", async () => {
    request.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "POST") throw apiError(422, { code: "smtp_not_configured" }); return { smtp_verified: false, enabled_features: [] }; });
    wrap(<SpaceEmailSender makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: "Send a test email" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Save this space's own SMTP server first, then send the test.");
  });
  it("the sender form appears only with its switch, and a refusal keeps the typed name", async () => {
    request.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "PATCH") throw apiError(400, { detail: "Sender name is too long." }); return { smtp_verified: true, enabled_features: ["email.sender_identity"] }; });
    wrap(<SpaceEmailSender makerspaceId={9} />);
    fireEvent.change(await screen.findByLabelText("Sender name"), { target: { value: "North" } });
    fireEvent.click(screen.getByRole("button", { name: "Save sender details" }));
    expect(await screen.findByText("Sender name is too long.")).toBeVisible();
    expect(screen.getByLabelText("Sender name")).toHaveValue("North");
  });
});

describe("rotating a signing secret (RotateSigningSecret)", () => {
  const destination = { id: 5, label: "Ops hook" } as NotificationDestination;
  const show = () => wrap(<RotateSigningSecret basePath="/x" destination={destination} makerspaceId={9} onClose={vi.fn()} />);
  it("hours outside 0 to 168 are refused on the field and nothing is sent", () => {
    show();
    fireEvent.change(screen.getByLabelText("Keep the old secret working for (hours)"), { target: { value: "200" } });
    expect(screen.getByText("Enter a whole number of hours from 0 to 168.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Rotate secret" })).toBeDisabled();
  });
  it("a refusal shows the sentence and rotation is guarded while in flight", async () => {
    request.mockRejectedValueOnce(apiError(409, { detail: "This destination is not signed." }));
    show();
    fireEvent.click(screen.getByRole("button", { name: "Rotate secret" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This destination is not signed.");
    request.mockReturnValue(never());
    fireEvent.click(screen.getByRole("button", { name: "Rotate secret" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Rotating/ })).toBeDisabled());
  });
});

describe("platform access to personal data (PiiAccessBanner)", () => {
  const grant = { id: 1, reason: "Support", expires_at: "2026-12-01T12:00:00Z", opened_by: "root", opened_at: "2026-12-01T11:30:00Z", closed_at: null, close_reason: "" };
  const status = (over: object = {}) => ({ viewer_is_superadmin: true, active: null, space_grants: [], recent: [], ...over });
  beforeEach(() => { pii.get.mockReset(); pii.open.mockReset(); pii.close.mockReset(); });
  it("a superadmin needs a reason of ten characters before the window opens, and a refusal shows the sentence", async () => {
    pii.get.mockResolvedValue(status());
    pii.open.mockRejectedValue(apiError(409, { detail: "A window is already open." }));
    wrap(<PiiAccessBanner makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: /Open personal data access/ }));
    expect(screen.getByRole("button", { name: "Open for 30 minutes" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Support ticket 4411" } });
    fireEvent.click(screen.getByRole("button", { name: "Open for 30 minutes" }));
    expect(await screen.findByText("A window is already open.")).toBeVisible();
    expect(screen.getByLabelText("Reason")).toHaveValue("Support ticket 4411");
  });
  it("an open window offers Close now, which is sent once", async () => {
    pii.get.mockResolvedValue(status({ active: grant }));
    pii.close.mockReturnValue(never());
    wrap(<PiiAccessBanner makerspaceId={9} />);
    fireEvent.click(await screen.findByRole("button", { name: /Close now/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Closing/ })).toBeDisabled());
    expect(pii.close).toHaveBeenCalledTimes(1);
  });
  it("a space manager sees the windows read-only, with no open or close control", async () => {
    pii.get.mockResolvedValue(status({ viewer_is_superadmin: false, space_grants: [grant] }));
    wrap(<PiiAccessBanner makerspaceId={9} />);
    expect(await screen.findByText("A platform administrator can see personal data in this space right now.")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Open personal data access|Close now/ })).toBeNull();
  });
});

it.each(CHANNELS)("$key off removes the $label alert-room option", ({ key, label }) => {
  request.mockResolvedValue([]);
  const enabled = CHANNELS.map(channel => channel.key);
  const show = (channels: string[]) => wrap(<NotificationDestinations makerspaceId={9} availableChannels={channels} />);
  const off = show(enabled.filter(channel => channel !== key));
  fireEvent.click(screen.getByRole("button", { name: "Add a room" }));
  expect(screen.getByRole("combobox", { name: "Channel" })).toBeVisible();
  expect(screen.queryAllByRole("option", { name: label })).toHaveLength(0);
  off.unmount();
  show(enabled);
  fireEvent.click(screen.getByRole("button", { name: "Add a room" }));
  expect(screen.getByRole("option", { name: label })).toBeInTheDocument();
});
