import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../../lib/api/errors";
import { EnrolPasskeyInPlace } from "../EnrolPasskeyInPlace";
import { PasskeyList } from "../PasskeyList";

const { request, create, setAccess } = vi.hoisted(() => ({ request: vi.fn(), create: vi.fn(), setAccess: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({
  ...await original<typeof import("../../../../lib/api")>(), staffRequest: request, setAccessToken: setAccess,
}));
vi.mock("../webauthn", async original => ({
  ...await original<typeof import("../webauthn")>(), createPasskey: create, passkeysSupported: () => true,
}));
const row = { id: 4, name: "Work laptop", created_at: "2026-10-01T10:00:00Z", last_used_at: null,
  backed_up: true, usable_here: true, rp_id: "spaceworks.test" };
const listing = { passkeys: [row], passkeys_allowed: true };
const ceremony = "fake-ceremony";
const credential = { id: "fake-passkey-credential" };
const post = (body: object) => ({ method: "POST", body: JSON.stringify(body) });
const passkeyList = () => <PasskeyList onRecoveryCodes={vi.fn()} onSignedOut={vi.fn()} />;
function mount(node: ReactNode) {
  const client = new QueryClient();
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return vi.spyOn(client, "invalidateQueries");
}
async function removal() {
  fireEvent.click(await screen.findByRole("button", { name: "Remove Work laptop" }));
  return within(screen.getByRole("dialog"));
}
beforeEach(() => {
  request.mockReset(); create.mockReset(); setAccess.mockReset();
});

it("sends one registration ceremony and refreshes account security after success", async () => {
  let finish!: (value: object) => void;
  request.mockResolvedValueOnce({ ceremony, options: {} }).mockReturnValueOnce(new Promise<object>(resolve => { finish = resolve; }));
  create.mockResolvedValueOnce(credential);
  const invalidate = mount(<EnrolPasskeyInPlace />);
  fireEvent.click(screen.getByRole("button", { name: "Add a passkey now" }));
  await waitFor(() => expect(request.mock.calls).toEqual([
    ["/auth/passkeys/register/options", post({})],
    ["/auth/passkeys/register/verify", post({ ceremony, credential, name: "" })],
  ]));
  const pending = screen.getByRole("button", { name: "Waiting for your device…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request).toHaveBeenCalledTimes(2);
  finish({ access: "fake-renewed-session" });
  await waitFor(() => expect(setAccess).toHaveBeenCalledWith("fake-renewed-session"));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff", "me"] });
});

it("stops passkey enrollment at the recent identity requirement", async () => {
  request.mockRejectedValueOnce(apiError(403, { code: "recent_reauth_required", detail: "Confirm your identity to continue. Verification lasts ten minutes." }));
  mount(<EnrolPasskeyInPlace />);
  fireEvent.click(screen.getByRole("button", { name: "Add a passkey now" }));
  expect(await screen.findByText("Confirm it's you, then try again.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(create).not.toHaveBeenCalled();
  expect(request.mock.calls).toEqual([["/auth/passkeys/register/options", post({})]]);
});

it("does not write on Cancel and keeps a mandatory last factor after server refusal", async () => {
  request.mockResolvedValueOnce(listing).mockRejectedValueOnce(apiError(403, { code: "last_factor" }));
  const invalidate = mount(passkeyList());
  const dialog = await removal();
  expect(dialog.getByText("Work laptop will stop working, and your other devices will be signed out. Remove it from your device's password manager too.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([["/auth/passkeys"]]);
  fireEvent.click((await removal()).getByRole("button", { name: "Remove passkey" }));
  expect(await screen.findByText("Staff need a second factor. Set up an authenticator or another passkey before removing this one.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.getByText("Work laptop")).toBeVisible();
  expect(request.mock.calls).toEqual([["/auth/passkeys"], ["/auth/passkeys/4", { method: "DELETE" }]]);
  expect(invalidate).not.toHaveBeenCalled();
  expect(setAccess).not.toHaveBeenCalled();
});

it("patches only the name and reloads the passkey list", async () => {
  request.mockResolvedValueOnce(listing).mockResolvedValueOnce({ ...row, name: "Desk key" })
    .mockResolvedValueOnce({ ...listing, passkeys: [{ ...row, name: "Desk key" }] });
  const invalidate = mount(passkeyList());
  fireEvent.click(await screen.findByRole("button", { name: "Rename Work laptop" }));
  fireEvent.change(screen.getByLabelText("Passkey name"), { target: { value: " Desk key " } });
  fireEvent.click(screen.getByRole("button", { name: "Save name" }));
  expect(await screen.findByText("Passkey renamed.")).toBeVisible();
  expect(request.mock.calls.slice(0, 2)).toEqual([
    ["/auth/passkeys"], ["/auth/passkeys/4", { method: "PATCH", body: JSON.stringify({ name: "Desk key" }) }],
  ]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["passkeys"] });
});

it("keeps Retry for unavailable passkey data but hides actions after session expiry", async () => {
  request.mockRejectedValueOnce(apiError(503, { detail: "Passkeys temporarily unavailable." }))
    .mockRejectedValueOnce(apiError(401, { code: "token_not_valid", detail: "Given token not valid for any token type" }));
  mount(passkeyList());
  expect(await screen.findByText("Passkeys temporarily unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Given token not valid for any token type")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Add a passkey" })).toBeNull();
});

it("refuses a duplicate passkey after the browser ceremony without changing the session", async () => {
  request.mockResolvedValueOnce({ ceremony, options: {} }).mockRejectedValueOnce(apiError(400, {
    code: "passkey_failed", detail: "This passkey is already registered.",
  }));
  create.mockResolvedValueOnce(credential);
  const invalidate = mount(<EnrolPasskeyInPlace />);
  fireEvent.click(screen.getByRole("button", { name: "Add a passkey now" }));
  expect(await screen.findByText("That passkey didn't work here. Try again, or use another way to sign in.")).toBeVisible();
  expect(setAccess).not.toHaveBeenCalled();
  expect(invalidate).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([
    ["/auth/passkeys/register/options", post({})],
    ["/auth/passkeys/register/verify", post({ ceremony, credential, name: "" })],
  ]);
});

it.each([
  [400, "rp_id_unavailable", "Passkeys can't be used on this address. Open Space Works from its usual address to use one."],
  [403, "passkeys_unavailable", "Passkeys are turned off for your account. Use your authenticator app instead."],
] as const)("keeps the browser ceremony closed on registration refusal %s %s", async (status, code, detail) => {
  request.mockRejectedValueOnce(apiError(status, { code }));
  const invalidate = mount(<EnrolPasskeyInPlace />);
  fireEvent.click(screen.getByRole("button", { name: "Add a passkey now" }));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(create).not.toHaveBeenCalled();
  expect(invalidate).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("does not delete the only sign-in credential or a passkey outside the caller's list", async () => {
  const detail = "This passkey is your only way to sign in. Add a password, a sign-in provider or another passkey first.";
  request.mockResolvedValueOnce(listing).mockRejectedValueOnce(apiError(403, { code: "last_credential", detail }))
    .mockRejectedValueOnce(apiError(404, { code: "not_found", detail: "Passkey not found." }));
  const invalidate = mount(passkeyList());
  fireEvent.click((await removal()).getByRole("button", { name: "Remove passkey" }));
  expect(await screen.findByText(detail)).toBeVisible();
  fireEvent.click((await removal()).getByRole("button", { name: "Remove passkey" }));
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([
    ["/auth/passkeys"], ["/auth/passkeys/4", { method: "DELETE" }], ["/auth/passkeys/4", { method: "DELETE" }],
  ]);
  expect(invalidate).not.toHaveBeenCalled();
  expect(setAccess).not.toHaveBeenCalled();
});
