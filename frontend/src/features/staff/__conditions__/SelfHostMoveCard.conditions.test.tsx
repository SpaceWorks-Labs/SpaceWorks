import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { SelfHostMoveCard } from "../SelfHostMoveCard";

// UIEB-EP: a Space Manager asks the operator to move the space to its own server.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const request = (status: string, over: object = {}) => ({ id: "m1", status, status_label: status, note: "", requested_at: new Date().toISOString(),
  decided_at: null, decision_note: "", exported_at: null, ...over });
function show(read: unknown) {
  api.staffRequest.mockImplementation((_path: string, init?: RequestInit) =>
    init?.method === "POST" ? Promise.resolve({ request: request("requested") }) : Promise.resolve(read));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><SelfHostMoveCard makerspaceId={7} /></QueryClientProvider>);
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("self-host move request by status", () => {
  it("no request yet: the form is offered", async () => {
    show({ request: null });
    expect(await screen.findByRole("button", { name: "Request a move to self-host" })).toBeVisible();
  });
  const open = async (status: string) => {
    show({ request: request(status) });
    expect(await screen.findByText("Your move request")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Request a move to self-host" })).toBeNull();
  };
  it("an open requested request hides the form so a second one cannot be sent", () => open("requested"));
  it("an open approved request hides the form so a second one cannot be sent", () => open("approved"));
  it("an open exporting request hides the form so a second one cannot be sent", () => open("exporting"));
  it("a declined request shows the operator's note and lets the manager ask again", async () => {
    show({ request: request("rejected", { decision_note: "Please wait until January." }) });
    expect(await screen.findByText("Please wait until January.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Request a move to self-host" })).toBeVisible();
  });
  it("a refusal shows the server's sentence and keeps the typed note", async () => {
    show({ request: null });
    const note = await screen.findByLabelText("Note for the platform operator");
    fireEvent.change(note, { target: { value: "March" } });
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "Only a Space Manager can ask for a move.", code: "forbidden" }));
    fireEvent.click(screen.getByRole("button", { name: "Request a move to self-host" }));
    expect(await screen.findByText("Only a Space Manager can ask for a move.")).toBeVisible();
    expect(note).toHaveValue("March");
  });
  it("sends one request while the first is in flight", async () => {
    show({ request: null });
    const button = await screen.findByRole("button", { name: "Request a move to self-host" });
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    fireEvent.click(button);
    await waitFor(() => expect(screen.getByRole("button", { name: /Sending/ })).toBeDisabled());
    expect(api.staffRequest.mock.calls.filter(call => call[1]?.method === "POST")).toHaveLength(1);
    finish({ request: request("requested") });
  });
});
