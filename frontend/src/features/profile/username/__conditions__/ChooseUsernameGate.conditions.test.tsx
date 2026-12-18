import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../../lib/api/errors";
import { ChooseUsernameGate } from "../ChooseUsernameGate";
import { clearUsernameReview, usernameKeys } from "../usernameApi";

const { request, check } = vi.hoisted(() => ({ request: vi.fn(), check: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({
  ...await original<typeof import("../../../../lib/api")>(), memberRequest: request, publicV1Request: check,
}));
vi.mock("../../../../lib/api/sessionTokens", async original => ({
  ...await original<typeof import("../../../../lib/api/sessionTokens")>(), hasSessionIdentity: () => true,
}));

const handle = "maker.test";
const me = { handle_required: true, handle_suggestion: handle, display_name: "Example Maker" };
const claim = ["/member/profile/handle", { method: "POST", body: JSON.stringify({ handle }) }];
function mount() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><ChooseUsernameGate /></QueryClientProvider>);
  return invalidate;
}
async function start() {
  const submit = await screen.findByRole("button", { name: "Use @maker.test" });
  await waitFor(() => expect(submit).toBeEnabled());
  fireEvent.click(submit);
}
beforeEach(() => {
  request.mockReset().mockResolvedValueOnce(me);
  check.mockReset().mockResolvedValue({ available: true, reason: "", suggestion: null });
});
afterEach(() => clearUsernameReview());

it("submits a normalized handle once and refreshes the session and profile", async () => {
  let finish!: (value: object) => void;
  request.mockReturnValueOnce(new Promise<object>(resolve => { finish = resolve; })).mockResolvedValueOnce({ handle, handle_required: false });
  const invalidate = mount();
  await start();
  const pending = await screen.findByRole("button", { name: "Saving…" });
  expect(pending).toBeDisabled();
  fireEvent.submit(pending.closest("form")!);
  expect(request.mock.calls).toEqual([["/auth/me"], claim]);
  finish({ handle });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(invalidate.mock.calls).toEqual([[{ queryKey: usernameKeys.required }], [{ queryKey: ["member", "profile"] }]]);
  expect(request.mock.calls).toEqual([["/auth/me"], claim, ["/auth/me"]]);
});

it("shows a claim-time field refusal even when the availability check was green", async () => {
  const detail = "This name is unavailable.";
  request.mockRejectedValueOnce(apiError(400, { handle: [detail] }));
  const invalidate = mount();
  await start();
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toBe(detail);
  expect(alert.closest("form")).toContainElement(screen.getByLabelText("Username"));
  expect(screen.getByLabelText("Username")).toHaveValue(handle);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(invalidate).not.toHaveBeenCalled();
});
