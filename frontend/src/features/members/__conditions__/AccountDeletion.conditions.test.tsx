import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberAccountDeletion } from "../MemberAccountDeletion";
import { AccountDeletionReauthentication } from "../AccountDeletionReauthentication";
import { deletionKey } from "../accountDeletionApi";
import { reauthenticationKey } from "../../auth/reauthenticationApi";

vi.mock("../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const path = "/auth/account/deletion";
const preview = { deletable: true, restorable: true, restore_reason: "Within the archive window.", blockers: [],
  reauth: { required: false, methods: ["password"] } };

it("sends deletion once when its confirmation is pending", async () => {
  const result = { deleted_at: "2026-10-01T00:00:00Z", purge_after: "2027-01-01T00:00:00Z" };
  let finish!: () => void;
  request.mockImplementation(async (_path, init) => {
    if (!init?.method) return preview;
    await new Promise<void>(resolve => { finish = resolve; });
    return result;
  });
  const deleted = vi.fn();
  show(<MemberAccountDeletion slug="lab" onDeleted={deleted} />);
  fireEvent.change(await screen.findByLabelText("Type DELETE to confirm"), { target: { value: "DELETE" } });
  fireEvent.click(screen.getByRole("button", { name: "Delete account permanently" }));
  const pending = await screen.findByRole("button", { name: "Deleting account…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([[path, { method: "POST", body: '{"confirm":"DELETE"}' }]]);
  finish();
  await waitFor(() => expect(deleted).toHaveBeenCalledExactlyOnceWith(result));
});

it("does not resubmit an identity check while pending and invalidates both checks", async () => {
  let finish!: (value: { verified: boolean; expires_in: number }) => void;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const verified = vi.fn();
  const client = show(<AccountDeletionReauthentication methods={["password"]} onVerified={verified} />);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const password = screen.getByLabelText("Current password");
  fireEvent.change(password, { target: { value: "current-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify identity for deletion" }));
  expect(await screen.findByRole("button", { name: "Verifying…" })).toBeDisabled();
  fireEvent.submit(password.closest("form")!);
  expect(request.mock.calls).toEqual([["/auth/reauth", { method: "POST", body: '{"password":"current-password","code":""}' }]]);
  finish({ verified: true, expires_in: 600 });
  await waitFor(() => expect(verified).toHaveBeenCalledOnce());
  expect(invalidate).toHaveBeenCalledWith({ queryKey: deletionKey() });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: reauthenticationKey });
});

it("shows failed identity proof without allowing a retry shortcut", async () => {
  request.mockRejectedValue(new StructuredApiError(401, { code: "authentication_failed", detail: "Identity verification failed." }));
  const verified = vi.fn();
  show(<AccountDeletionReauthentication methods={["password"]} onVerified={verified} />);
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "wrong-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify identity for deletion" }));
  expect(await screen.findByText("Identity verification failed.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(verified).not.toHaveBeenCalled();
});

it("offers Retry if the identity provider is unavailable", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "reauth_unavailable", detail: "Identity provider or email delivery is unavailable. Try again later." }))
    .mockResolvedValue({ verified: true, expires_in: 600 });
  const verified = vi.fn();
  show(<AccountDeletionReauthentication methods={["password"]} onVerified={verified} />);
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "current-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify identity for deletion" }));
  expect(await screen.findByText("Identity provider or email delivery is unavailable. Try again later.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(verified).toHaveBeenCalledOnce());
  expect(request.mock.calls).toEqual(Array.from({ length: 2 }, () => [
    "/auth/reauth", { method: "POST", body: '{"password":"current-password","code":""}' },
  ]));
});
