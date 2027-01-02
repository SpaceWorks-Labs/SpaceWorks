import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { SelfhostMoveDialog } from "../SelfhostMoveDialog";
import type { MoveAction, SelfhostMove } from "../selfhostMovesApi";

// UIEB-EP: the platform operator's decision on a self-host move (approve, decline, export, delete the file).
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const move = { id: "m-1", makerspace: 7, makerspace_name: "North Lab", status: "requested", status_label: "Requested", note: "", requested_at: "2026-11-01T00:00:00Z",
  decided_at: null, decision_note: "", recipient_fingerprint: "", exported_at: null, artifact_sha256: "", failure_code: "", has_file: false } as SelfhostMove;
function show(action: MoveAction) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const onClose = vi.fn();
  render(<QueryClientProvider client={client}><SelfhostMoveDialog move={move} action={action} onClose={onClose} /></QueryClientProvider>);
  return { invalidate, onClose };
}
beforeEach(() => { api.staffRequest.mockReset(); });
// The export form is offered once the personal-data window is known to be open.
vi.mock("../../../../lib/api/piiAccess", async original => ({ ...(await original<object>()),
  getPiiAccess: () => Promise.resolve({ viewer_is_superadmin: true, pii_visible: true }) }));

describe("self-host move decisions", () => {
  it("approve: sends the note, closes and reloads the move list", async () => {
    api.staffRequest.mockResolvedValue(move);
    const { invalidate, onClose } = show("approve");
    fireEvent.change(screen.getByLabelText("Note (optional)"), { target: { value: " Go ahead " } });
    fireEvent.click(screen.getByRole("button", { name: "Approve move" }));
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(api.staffRequest).toHaveBeenCalledWith("/admin/platform/selfhost-moves/m-1/approve", expect.objectContaining({ body: JSON.stringify({ note: "Go ahead" }) }), "platform");
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-selfhost-moves"] });
  });
  it("decline: names the space and says it stays on the platform", () => {
    show("reject");
    expect(screen.getByText("The request from North Lab is closed and the space stays on this platform.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Decline move" })).toBeVisible();
  });
  it("export: needs a valid age key, and says what is wrong with an invalid one", async () => {
    show("export");
    expect(await screen.findByRole("button", { name: "Start export" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/The new server's encryption key/), { target: { value: "not-a-key" } });
    expect(screen.getByText("This is not a valid encryption key. It starts with age1.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Start export" })).toBeDisabled();
  });
  it("export: a valid key is sent as the recipient", async () => {
    api.staffRequest.mockResolvedValue(move);
    const { onClose } = show("export");
    const key = "age1" + "q".repeat(30);
    fireEvent.change(await screen.findByLabelText(/The new server's encryption key/), { target: { value: key } });
    fireEvent.click(screen.getByRole("button", { name: "Start export" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(JSON.parse(api.staffRequest.mock.calls[0][1].body)).toEqual({ recipient: key });
  });
  it("delete file: a danger confirm that says the download ends", () => {
    show("discard");
    expect(screen.getByText("The encrypted export of North Lab is deleted from storage and can no longer be downloaded.")).toBeVisible();
  });
  it("a refusal stays in the dialog and the dialog does not close", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This move was already decided.", code: "move_decided" }));
    const { onClose } = show("approve");
    fireEvent.click(screen.getByRole("button", { name: "Approve move" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/already decided|didn't work/i);
    expect(onClose).not.toHaveBeenCalled();
  });
  it("sends the decision once while the request is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show("approve");
    fireEvent.click(screen.getByRole("button", { name: "Approve move" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("button", { name: /Approve move|Working|Saving/ }));
    expect(api.staffRequest).toHaveBeenCalledTimes(1);
    finish(move);
  });
});
