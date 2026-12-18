import { WhatsAppApprovalRefresh } from "../WhatsAppApprovalRefresh";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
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


const base = "/integrations/makerspace/8";
const route = base + "/whatsapp/twilio/templates/refresh";
const channel = base + "/channels/whatsapp";
const call = [route, { method: "POST", body: "{}" }];
const binding = { event: "notification_opt_in", audience: "member", locale: "en", template_name: "HX123", variables: ["code"], approved: true };

it("uses only staff approval and channel routes and refreshes the channel cache once", async () => {
  let finish!: (result: unknown) => void;
  staffRequest.mockImplementation((path, init) => {
    if (path === route && init?.method === "POST") return new Promise(resolve => { finish = resolve; });
    if (path === channel && !init) return Promise.resolve({ templates: [binding] });
    throw new Error("Unexpected staff route");
  });
  const refreshed = vi.fn();
  const { invalidate } = mount(<WhatsAppApprovalRefresh makerspaceId={8} disabled={false} onRefresh={refreshed} />);
  fireEvent.click(screen.getByRole("button", { name: "Refresh approval" }));
  const pending = await screen.findByRole("button", { name: "Refreshing approval…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(staffRequest.mock.calls).toEqual([call]);
  finish({ checked: 2, approved: 1, unavailable: 1 });
  expect(await screen.findByText("1 of 2 templates approved. Some approvals could not be checked. Try refreshing again.")).toBeVisible();
  expect(staffRequest.mock.calls).toEqual([call, [channel]]);
  expect(memberRequest).not.toHaveBeenCalled();
  expect(refreshed).toHaveBeenCalledExactlyOnceWith([binding]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: ["notify-contract", 8, "channels"] });
});

it.each([
  [403, "permission_denied", { detail: "Channel settings require a Space Manager." }, "Channel settings require a Space Manager."],
  [404, "not_found", { detail: "Not found." }, "This item doesn't exist or you can't access it."],
  [404, "module_disabled", { detail: "WhatsApp is turned off." }, "WhatsApp is turned off."],
  [400, undefined, { credentials: ["Twilio configuration is incomplete or invalid."] }, "Twilio configuration is incomplete or invalid."],
  [400, undefined, { channel: ["Integration changed; refresh again."] }, "Integration changed; refresh again."],
  [400, undefined, { templates: ["At most 100 template bindings."] }, "At most 100 template bindings."],
] as const)("shows a staff refresh refusal %s %s without Retry", async (status, code, body, copy) => {
  staffRequest.mockRejectedValue(apiError(status, { ...body, code }));
  const refreshed = vi.fn();
  const { client, invalidate } = mount(<WhatsAppApprovalRefresh makerspaceId={8} disabled={false} onRefresh={refreshed} />);
  fireEvent.click(screen.getByRole("button", { name: "Refresh approval" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(staffRequest.mock.calls).toEqual([call]);
  expect(refreshed).not.toHaveBeenCalled();
  expect(invalidate).not.toHaveBeenCalled();
});

it("retries an outage without calling a template detail route", async () => {
  let available = false;
  staffRequest.mockImplementation(async path => {
    if (path === channel) return { templates: [binding] };
    if (path !== route) throw new Error("Unexpected route");
    if (!available) throw apiError(503, { code: "unavailable", detail: "Approval is temporarily unavailable." });
    return { checked: 1, approved: 1, unavailable: 0 };
  });
  const { client } = mount(<WhatsAppApprovalRefresh makerspaceId={8} disabled={false} onRefresh={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Refresh approval" }));
  expect(await screen.findByText("Approval is temporarily unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "unavailable" });
  available = true;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("1 of 1 templates approved.")).toBeVisible();
  expect(staffRequest.mock.calls).toEqual([call, call, [channel]]);
});
