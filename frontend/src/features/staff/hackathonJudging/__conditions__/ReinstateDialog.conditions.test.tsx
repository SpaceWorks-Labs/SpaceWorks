import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { ReinstateDialog } from "../ReinstateDialog";

// UIEB-EP: undoing a disqualification. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const project = { id: 8, version: 5, title: "Robo Arm" };
function show(shown: typeof project | null = project) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const onClose = vi.fn();
  render(<QueryClientProvider client={client}><ReinstateDialog eventId={4} project={shown} onClose={onClose} /></QueryClientProvider>);
  return { invalidate, onClose };
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("reinstate a disqualified project", () => {
  it("no project selected: nothing is shown", () => {
    show(null);
    expect(screen.queryByRole("button", { name: "Reinstate project" })).toBeNull();
  });
  it("needs a reason before it can send, and says it is recorded in the history", () => {
    show();
    expect(screen.getByRole("button", { name: "Reinstate project" })).toBeDisabled();
    expect(screen.getByText("Recorded in the event history.")).toBeVisible();
  });
  it("sends the version and reason, then reloads projects and judging, and closes", async () => {
    api.staffRequest.mockResolvedValue({ restored_assignments: 2, skipped_assignments: 0 });
    const { invalidate, onClose } = show();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: " Appeal upheld " } });
    fireEvent.click(screen.getByRole("button", { name: "Reinstate project" }));
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
    expect(api.staffRequest).toHaveBeenCalledWith("/admin/events/4/submissions/8/reinstate/", expect.anything());
    expect(JSON.parse(api.staffRequest.mock.calls[0][1].body)).toMatchObject({ expected_version: 5, reason: "Appeal upheld" });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["programme-projects", 4] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["hackathon-judging"] });
  });
  it("a refund already paid out is refused in plain words and the dialog stays open with the typed reason", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "raw", code: "fee_refunded" }));
    const { onClose } = show();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "Appeal upheld" } });
    fireEvent.click(screen.getByRole("button", { name: "Reinstate project" }));
    expect(await screen.findByText("The entry fee was already refunded, so this project cannot be reinstated.")).toBeVisible();
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Reason")).toHaveValue("Appeal upheld");
  });
  it("a project that is not disqualified is refused in plain words", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "raw", code: "not_disqualified" }));
    show();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Reinstate project" }));
    expect(await screen.findByText("This project is not disqualified, so there is nothing to reinstate.")).toBeVisible();
  });
  it("sends once and locks Cancel while the request is in flight", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Reinstate project" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled());
    expect(api.staffRequest).toHaveBeenCalledTimes(1);
    finish({ restored_assignments: 0, skipped_assignments: 0 });
  });
});
