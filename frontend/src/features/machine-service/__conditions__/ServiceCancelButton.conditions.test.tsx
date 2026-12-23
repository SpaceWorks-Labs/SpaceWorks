import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { cancelOwnServiceRequest } from "../api";
import { ServiceCancelButton } from "../ServiceCancelButton";

vi.mock("../../../lib/api", () => ({ memberRequest: vi.fn() }));
const request = vi.mocked(memberRequest);
const path = "/member/machine-service/requests/7/cancel";
const statusKey = ["public-machine-service-status", "private"];
const ownerKey = ["machine-service-owner", "private"];
beforeEach(() => { request.mockReset(); });

function confirm() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>
    <ServiceCancelButton title="Bracket" onCancel={() => cancelOwnServiceRequest(7)} invalidate={[statusKey, ownerKey]} />
  </QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Cancel job" }));
  const dialog = screen.getByRole("dialog", { name: "Cancel this job?" });
  return { client, invalidate, dialog, button: within(dialog).getByRole("button", { name: "Yes, cancel job" }) };
}

it("cancels once on a double confirmation and refreshes the owner and tracker", async () => {
  let finish!: (value: unknown) => void;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const { button, dialog, invalidate } = confirm();
  expect(within(dialog).getByText('Cancel "Bracket"? Any reserved material goes back to its pool. If you have already paid, the space will review your refund. This can\'t be undone.')).toBeVisible();
  expect(request).not.toHaveBeenCalled();
  act(() => { fireEvent.click(button); fireEvent.click(button); });
  expect(await within(dialog).findByRole("button", { name: "Cancelling…" })).toBeDisabled();
  expect(request).toHaveBeenCalledExactlyOnceWith(path, { method: "POST", body: "{}" });
  finish({ status: "cancelled" });
  expect(await screen.findByRole("button", { name: "Cancelled" })).toBeDisabled();
  expect(invalidate.mock.calls).toEqual([[{ queryKey: statusKey }], [{ queryKey: ownerKey }]]);
});

it.each([
  [403, "permission_denied", "This job is already running; ask the staff to stop it.", "This job is already running; ask the staff to stop it."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "Machine service is turned off for this makerspace.", "Machine service is turned off for this makerspace."],
  [409, "service_invalid_transition", "Cannot transition machine service request from collected to cancelled.", "Cannot transition machine service request from collected to cancelled."],
] as const)("shows %s %s inside the confirmation without an immediate retry", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { button, dialog, client, invalidate } = confirm();
  fireEvent.click(button);
  expect((await within(dialog).findByRole("alert")).textContent).toBe(message);
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(within(dialog).queryByRole("button", { name: "Yes, cancel job" })).not.toBeInTheDocument();
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  expect(request).toHaveBeenCalledTimes(1);
  expect(invalidate).not.toHaveBeenCalled();
});

it("allows staff or members to retry the same confirmation after a server outage", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "The service is unavailable." }))
    .mockResolvedValueOnce({ status: "cancelled" });
  const { button, dialog, client } = confirm();
  fireEvent.click(button);
  expect((await within(dialog).findByRole("alert")).textContent).toBe("The service is unavailable.");
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Cancelled" })).toBeDisabled());
  expect(request.mock.calls).toEqual([[path, { method: "POST", body: "{}" }], [path, { method: "POST", body: "{}" }]]);
});
