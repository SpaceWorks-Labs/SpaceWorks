import { MemoryRouter } from "react-router-dom";
import { DeliveryLogScreen } from "../DeliveryLogScreen";
import { SuppressionAdmin } from "../SuppressionAdmin";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { apiError } from "../../../lib/api/errors";

const { staffRequest, memberRequest, publicV1Request } = vi.hoisted(() => ({
  staffRequest: vi.fn(), memberRequest: vi.fn(), publicV1Request: vi.fn(),
}));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest, memberRequest, publicV1Request }));
beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); publicV1Request.mockReset(); });

function mount(node: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const view = render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, invalidate, ...view };
}


const base = "/integrations/makerspace/7";
const suppression = base + "/email-suppressions";
const retryPath = base + "/delivery-logs/email/9/retry";
const failed = { id: 9, kind: "email", channel: "email", feature: "members", event: "joined", destination_label: "Member",
  status: "failed", attempts: 2, retry_generation: 7, error: "SMTP unavailable", created_at: "2026-10-10T00:00:00Z", can_retry: true };
const row = { id: 3, reason: "bounce", address_hash: "private-hash", created_at: "2026-10-10T00:00:00Z" };
const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method);

it("guards delivery retry while queued and refreshes the delivery log", async () => {
  let complete!: (data: unknown) => void;
  let rows = [failed];
  staffRequest.mockImplementation(async (path, init) => {
    if (path === retryPath && init?.method === "POST") return new Promise(resolve => { complete = resolve; });
    if (path.endsWith("/notification-destinations")) return [];
    return page(rows);
  });
  const { client, invalidate } = mount(<MemoryRouter><DeliveryLogScreen makerspaceId={7} /></MemoryRouter>);
  const retry = await screen.findByRole("button", { name: "Retry failed delivery" });
  fireEvent.click(retry);
  await waitFor(() => expect(retry).toBeDisabled());
  fireEvent.click(retry);
  expect(writes()).toEqual([[retryPath, { method: "POST", body: '{"generation":7}' }]]);
  // Queued just now: the worker has it, so no second send is offered.
  rows = [{ ...failed, status: "pending", error: "", created_at: new Date().toISOString(), can_retry: false }];
  complete(rows[0]);
  await waitFor(() => expect(retry).not.toBeInTheDocument());
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["notification-deliveries", 7] });
  // Still queued after more than 20 minutes: its worker stopped, so Retry is offered again.
  rows = [{ ...failed, status: "pending", error: "", created_at: new Date(Date.now() - 21 * 60_000).toISOString() }];
  await client.invalidateQueries({ queryKey: ["notification-deliveries", 7] });
  expect(await screen.findByRole("button", { name: "Retry failed delivery" })).toBeEnabled();
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action.", false],
  [503, "unavailable", "Delivery testing is unavailable.", "Delivery testing is unavailable.", true],
] as const)("shows a delivery-test %s %s and offers Retry only on outage", async (status, code, detail, copy, retry) => {
  staffRequest.mockImplementation(async (path, init) => {
    if (path === base + "/delivery-test" && init?.method === "POST") throw apiError(status, { code, detail });
    return path.endsWith("/notification-destinations") ? [] : page([]);
  });
  const { client, invalidate } = mount(<MemoryRouter><DeliveryLogScreen makerspaceId={7} /></MemoryRouter>);
  fireEvent.click(screen.getByRole("button", { name: "Send test" }));
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.click(dialog.getByRole("button", { name: "Send test" }));
  expect(await dialog.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  if (retry) expect(dialog.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(dialog.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(writes()).toEqual([[base + "/delivery-test", { method: "POST", body: "{}" }]]);
  expect(invalidate).not.toHaveBeenCalled();
});

it("cancels suppression removal, then removes exactly one row and refreshes the list", async () => {
  let removed = false;
  staffRequest.mockImplementation(async (path, init) => {
    if (path === suppression + "/3" && init?.method === "DELETE") { removed = true; return; }
    return page(removed ? [] : [row]);
  });
  const { invalidate } = mount(<SuppressionAdmin makerspaceId={7} embedded />);
  const remove = await screen.findByRole("button", { name: "Remove suppression" });
  fireEvent.click(remove);
  const confirm = () => within(screen.getByRole("dialog", { name: "Remove suppression?" }));
  expect(confirm().getByText("Mail to this address can resume. Continue only after resolving the delivery problem.")).toBeVisible();
  fireEvent.click(confirm().getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(remove);
  fireEvent.click(confirm().getByRole("button", { name: "Remove suppression" }));
  await waitFor(() => expect(remove).not.toBeInTheDocument());
  expect(writes()).toEqual([[suppression + "/3", { method: "DELETE" }]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["notification-suppressions", 7] });
});

it("places a suppression validation message on email and keeps the entered address", async () => {
  staffRequest.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw apiError(400, { address: ["Enter a valid email address."] });
    return page([]);
  });
  const { client, invalidate } = mount(<SuppressionAdmin makerspaceId={7} embedded />);
  const address = screen.getByRole("textbox", { name: "Email address" });
  fireEvent.change(address, { target: { value: "bounce@example.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Suppress email" }));
  await waitFor(() => expect(address).toHaveAccessibleDescription("Enter a valid email address."));
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  expect(address).toHaveValue("bounce@example.test");
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
  expect(writes()).toEqual([[suppression, { method: "POST", body: '{"address":"bounce@example.test","reason":"bounce"}' }]]);
});

it("offers no Retry on a failed delivery the server says cannot be sent again", async () => {
  staffRequest.mockImplementation(async path => path.endsWith("/notification-destinations") ? [] : page([{ ...failed, can_retry: false }]));
  mount(<MemoryRouter><DeliveryLogScreen makerspaceId={7} /></MemoryRouter>);
  expect(await screen.findByText(/SMTP unavailable/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry failed delivery" })).not.toBeInTheDocument();
});

it.each([
  [{ status: ["Only failed deliveries may be retried."] }, "Only failed deliveries may be retried."],
  [{ module: ["This delivery channel is disabled."] }, "This delivery channel is disabled."],
  [{ detail: ["This email has no stored content to retry."] }, "This email has no stored content to retry."],
  [{ detail: ["Delivery is deferred or requires acceptance reconciliation."] }, "Delivery is deferred or requires acceptance reconciliation."],
] as const)("shows the delivery retry validation response %j without a second retry control", async (body, copy) => {
  staffRequest.mockImplementation(async (path, init) => {
    if (path === retryPath && init?.method === "POST") throw apiError(400, body);
    return path.endsWith("/notification-destinations") ? [] : page([failed]);
  });
  const { client, invalidate } = mount(<MemoryRouter><DeliveryLogScreen makerspaceId={7} /></MemoryRouter>);
  fireEvent.click(await screen.findByRole("button", { name: "Retry failed delivery" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: /Retry/ })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
  expect(writes()).toEqual([[retryPath, { method: "POST", body: '{"generation":7}' }]]);
});
