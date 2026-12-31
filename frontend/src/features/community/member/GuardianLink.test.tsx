import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation, useSearchParams } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { useMemberReturn } from "../../members/useMemberReturn";
import { GuardianConsentPanel } from "./GuardianConsentPanel";
import { forgetGuardianLink, pendingGuardianLink } from "./guardianLink";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn() }));

const terms = { id: 1, version: "v2", body: "I agree to supervise.", is_active: true, created_at: "", superseded_at: null };
const dependents = [{ profile_id: 6, dependent_name: "Sam", consent_state: "none", consent_valid_until: null, consents: [] }];
const openSignIn = vi.fn();

function Page({ signedIn }: { signedIn: boolean }) {
  const [search] = useSearchParams();
  useMemberReturn(search, { unauthenticated: !signedIn, signedIn, openSignIn });
  const { pathname, hash } = useLocation();
  return <><output>{pathname + hash}</output>{signedIn ? <GuardianConsentPanel makerspaceId={3} /> : null}</>;
}
const open = (path: string, signedIn = true) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter initialEntries={[path]}><Page signedIn={signedIn} /></MemoryRouter></QueryClientProvider>);

beforeEach(() => { vi.mocked(memberRequest).mockReset(); openSignIn.mockReset(); forgetGuardianLink(); });

it("connects the guardian from the e-mailed link and then offers the consent to sign (screens-07 r2 F1)", async () => {
  vi.mocked(memberRequest).mockImplementation(async (_path, options) => ({ terms, dependents: options?.method === "POST" ? dependents : [] }));
  open("/m/lab/member#guardian=ab%3Acd");
  expect(await screen.findByText("/m/lab/member")).toBeInTheDocument(); // the token left the address bar
  fireEvent.click(await screen.findByRole("button", { name: "Continue as guardian" }));
  expect(await screen.findByRole("button", { name: "Read and sign" })).toBeEnabled();
  expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/guardian-consents", { method: "POST", body: JSON.stringify({ token: "ab:cd" }) });
  expect(screen.queryByText("This space named you as a guardian")).toBeNull();
  expect(pendingGuardianLink()).toBeNull();
});

it("asks a signed-out guardian to sign in first and keeps the link for afterwards", async () => {
  open("/m/lab/member#guardian=token-1", false);
  await waitFor(() => expect(openSignIn).toHaveBeenCalledTimes(1));
  expect(pendingGuardianLink()).toBe("token-1");
});

it("says why another account cannot use the link and keeps it for the right one", async () => {
  vi.mocked(memberRequest).mockImplementation(async (_path, options) => {
    if (options?.method === "POST") throw new StructuredApiError(403, { code: "guardian_link_other_email", detail: "Sign in with the account whose verified e-mail address this link was sent to." });
    return { terms, dependents: [] };
  });
  open("/m/lab/member#guardian=token-1");
  fireEvent.click(await screen.findByRole("button", { name: "Continue as guardian" }));
  expect(await screen.findByText(/verified e-mail address this link was sent to/)).toBeVisible();
  expect(pendingGuardianLink()).toBe("token-1");
});

it("says that a damaged link does not work instead of a bare not found", async () => {
  vi.mocked(memberRequest).mockImplementation(async (_path, options) => {
    if (options?.method === "POST") throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    return { terms, dependents: [] };
  });
  open("/m/lab/member#guardian=tok");
  fireEvent.click(await screen.findByRole("button", { name: "Continue as guardian" }));
  expect(await screen.findByText("This link is invalid or has expired. Ask the space for a new one.")).toBeVisible();
  expect(screen.queryByText("Not found.")).toBeNull();
});

// screens-07 r3 F1 (decision 2291): a stranger connected through a mistyped address had no way out.
it("lets the connected account say it is not the guardian", async () => {
  vi.mocked(memberRequest).mockImplementation(async (_path, options) => ({ terms, dependents: options?.method === "POST" ? [] : dependents }));
  open("/m/lab/member");
  fireEvent.click(await screen.findByRole("button", { name: "I'm not the guardian" }));
  const dialog = await screen.findByRole("dialog", { name: "You are not Sam's guardian?" });
  expect(within(dialog).getByText(/A signature given at the desk still counts/)).toBeVisible();  // screens-07 r4 F5
  fireEvent.click(within(dialog).getByRole("button", { name: "I'm not the guardian" }));
  await waitFor(() => expect(screen.queryByText("Guardian consent")).toBeNull());
  expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/guardian-consents/6/leave", expect.objectContaining({ method: "POST" }));
});
