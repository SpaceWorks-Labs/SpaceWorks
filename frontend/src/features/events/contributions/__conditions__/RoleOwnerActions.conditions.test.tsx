import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { RoleOwnerActions } from "../RoleOwnerActions";

// UIEB-EP: a member withdraws, declines or exports their own role (volunteer, mentor, judge). Also covers the shared
// `useProgrammeCommand` in `contributions/api.ts` (idempotency key, reload on success and on a 409).
const api = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), memberRequest: api.request, staffRequest: api.request }));

const scope = { accountId: 17, makerspaceId: 9, eventId: 42 };
const row = (allowed: string[]) => ({ id: 81, event_id: 42, version: 4, state: "approved", allowed_actions: allowed, role: "volunteer", posting_id: 12, save_intent: null }) as never;
function show(allowed: string[], completionReady = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const onSaved = vi.fn();
  render(<QueryClientProvider client={client}><RoleOwnerActions scope={scope} row={row(allowed)} completionReady={completionReady} onSaved={onSaved} /></QueryClientProvider>);
  return { invalidate, onSaved };
}
const confirm = (title: string, button: string) => fireEvent.click(within(screen.getByRole("dialog", { name: title })).getByRole("button", { name: button }));
const chooseReason = () => fireEvent.change(within(screen.getByRole("dialog")).getByLabelText("Reason"),
  { target: { value: "plans_changed" } });
beforeEach(() => { api.request.mockReset(); });

describe("owner actions on my role", () => {
  it("offers only the actions the server allows for this state", () => {
    show([]);
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("withdraw: confirms first, sends the version and an idempotency key, then reloads the programme", async () => {
    api.request.mockResolvedValue({ id: 81 });
    const { invalidate, onSaved } = show(["withdraw"]);
    fireEvent.click(screen.getByRole("button", { name: "Withdraw my application" }));
    expect(api.request).not.toHaveBeenCalled();
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Withdraw my application" })).toBeDisabled();
    chooseReason();
    confirm("Withdraw this application?", "Withdraw my application");
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(81));
    const [path, init] = api.request.mock.calls[0];
    expect(path).toBe("/member/makerspaces/9/events/42/role-applications/81/withdraw/");
    expect(init.headers["Idempotency-Key"]).toBeTruthy();
    expect(JSON.parse(init.body)).toMatchObject({ expected_version: 4, reason_code: "plans_changed" });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event", 42] });
  });
  it("decline is offered only once completion is ready", () => {
    show(["decline"], false);
    expect(screen.queryByRole("button", { name: "Decline role invitation" })).toBeNull();
  });
  it("a stale version says it changed elsewhere and reloads what the member sees", async () => {
    api.request.mockRejectedValue(new StructuredApiError(409, { detail: "raw", code: "stale_version" }));
    const { invalidate, onSaved } = show(["withdraw"]);
    fireEvent.click(screen.getByRole("button", { name: "Withdraw my application" }));
    chooseReason();
    confirm("Withdraw this application?", "Withdraw my application");
    expect(await screen.findByRole("alert")).toHaveTextContent("This changed in another session. Refresh, review the current state, and try again.");
    expect(onSaved).not.toHaveBeenCalled();
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event-programme", 42] }));
  });
  it("sends one command while the first is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.request.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show(["withdraw"]);
    fireEvent.click(screen.getByRole("button", { name: "Withdraw my application" }));
    chooseReason();
    confirm("Withdraw this application?", "Withdraw my application");
    await waitFor(() => expect(api.request).toHaveBeenCalledTimes(1));
    expect(api.request).toHaveBeenCalledTimes(1);
    finish({ id: 81 });
  });
});
