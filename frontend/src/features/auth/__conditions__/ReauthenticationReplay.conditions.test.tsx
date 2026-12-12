import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { API_V1_URL, clearAccessToken, setAccessToken } from "../../../lib/api";
import { OrganizationLeaveCard } from "../../organizationLeave/OrganizationLeaveCard";
import { ReauthenticationDialog } from "../ReauthenticationDialog";

const leavePath = API_V1_URL + "/member/organizations/5/leave/";
const verifyPath = API_V1_URL + "/auth/reauth";
const refusal = "Confirm your identity to continue. Verification lasts ten minutes.";
const reply = (body: object, status = 200) => Response.json(body, { status });
const blocked = () => reply({ code: "recent_reauth_required", detail: refusal }, 403);
const options = (verified = false) => reply({ verified, password_available: true, mfa_enabled: true, providers: [], passkey_available: false });
function tokenFor(sid: string) {
  const payload = btoa(JSON.stringify({ user_id: 7, sid, surface: "member" }));
  return `fake-header.${payload}.fake-signature`;
}
const originalToken = tokenFor("fake-browser-session");

function verificationServer() {
  let verifiedSession: string | null = null;
  let finishVerification!: () => void;
  const request = vi.fn(async (path: string, init: RequestInit) => {
    const authorization = new Headers(init.headers).get("Authorization");
    const verified = verifiedSession !== null && authorization === verifiedSession;
    if (path === verifyPath && init.method === undefined) return options(verified);
    if (path === verifyPath && init.method === "POST") return new Promise<Response>(resolve => {
      finishVerification = () => {
        verifiedSession = authorization;
        resolve(reply({ verified: true, expires_in: 600 }));
      };
    });
    if (path === leavePath && init.method === "POST") {
      return verified ? reply({ organization_id: 5, state: "left", allowed_actions: [] }) : blocked();
    }
    throw new Error(`Unexpected request: ${init.method ?? "GET"} ${path}`);
  });
  return { request, finishVerification: () => finishVerification() };
}

function mount(request: ReturnType<typeof vi.fn>) {
  vi.stubGlobal("fetch", request);
  setAccessToken(originalToken, "person");
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <OrganizationLeaveCard organizationId={5} name="Mill Club" version={7} />
    <ReauthenticationDialog />
  </MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole("checkbox", { name: "I understand that my organization access will end" }));
  fireEvent.click(screen.getByRole("button", { name: "Leave organization" }));
}
async function enterProof() {
  fireEvent.change(await screen.findByLabelText("Current password"), { target: { value: "fake-current-password" } });
  fireEvent.change(screen.getByLabelText("Authenticator code"), { target: { value: "123456" } });
}
afterEach(() => { clearAccessToken("person"); vi.unstubAllGlobals(); });

it("replays the same protected write only when the original browser session is verified", async () => {
  const { request, finishVerification } = verificationServer();
  mount(request);
  await enterProof();
  expect(request.mock.calls.map(([path, init]) => [path, init.method])).toEqual([[leavePath, "POST"], [verifyPath, undefined]]);
  fireEvent.click(screen.getByRole("button", { name: "Verify identity" }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(3));
  expect(request.mock.calls.map(([path, init]) => [path, init.method])).toEqual([
    [leavePath, "POST"], [verifyPath, undefined], [verifyPath, "POST"],
  ]);
  const [initial, statusRead, verification] = request.mock.calls;
  const headers = new Headers(initial[1].headers);
  const id = headers.get("Idempotency-Key");
  expect(id).toMatch(/^[a-f0-9-]{36}$/i);
  expect(headers.get("Authorization")).toBe(`Bearer ${originalToken}`);
  expect(initial[1].body).toBe(JSON.stringify({ operation_id: id, expected_version: 7 }));
  expect(new Headers(verification[1].headers).get("Authorization")).toBe(`Bearer ${originalToken}`);
  expect(verification[1].body).toBe(JSON.stringify({ password: "fake-current-password", code: "123456" }));

  finishVerification();
  expect(await screen.findByText("You have left Mill Club.")).toBeVisible();
  const later = request.mock.calls.slice(3);
  const statusReads = later.filter(([, init]) => init.method === undefined);
  expect(statusReads).toContainEqual(statusRead);
  for (const read of statusReads) expect(read).toEqual(statusRead);
  expect(later.filter(([, init]) => init.method !== undefined)).toEqual([initial]);
});

it("leaves the original write refused when a replacement browser session is verified", async () => {
  const { request, finishVerification } = verificationServer();
  mount(request);
  await enterProof();
  const replacement = tokenFor("fake-replacement-session");
  setAccessToken(replacement, "person");
  fireEvent.click(screen.getByRole("button", { name: "Verify identity" }));
  await waitFor(() => {
    const writes = request.mock.calls.filter(([, init]) => init.method === "POST");
    expect(writes.map(([path, init]) => [path, new Headers(init.headers).get("Authorization")])).toEqual([
      [leavePath, `Bearer ${originalToken}`], [verifyPath, `Bearer ${replacement}`],
    ]);
  });
  finishVerification();
  expect((await screen.findByRole("alert")).textContent).toBe(refusal);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByText("You have left Mill Club.")).toBeNull();
  expect(request.mock.calls.filter(([path]) => path === leavePath)).toEqual([request.mock.calls[0]]);
});

it("does not replay the protected write if the person cancels the verification dialog", async () => {
  const request = vi.fn().mockResolvedValueOnce(blocked()).mockResolvedValueOnce(options());
  mount(request);
  await screen.findByLabelText("Current password");
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect((await screen.findByRole("alert")).textContent).toBe(refusal);
  expect(request.mock.calls.map(([path]) => path)).toEqual([leavePath, verifyPath]);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
