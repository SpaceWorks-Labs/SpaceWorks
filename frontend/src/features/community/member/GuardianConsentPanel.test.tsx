import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { memberRequest } from "../../../lib/api";
import { operationId } from "../../guestPasses/api";
import { GuardianConsentPanel } from "./GuardianConsentPanel";

vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));
vi.mock("../../guestPasses/api", async original => ({
  ...await original<typeof import("../../guestPasses/api")>(), operationId: vi.fn(),
}));

it("confirms withdrawal and sends a fresh operation id when consent is signed again", async () => {
  const firstId = "00000000-0000-4000-8000-000000000001";
  const secondId = "00000000-0000-4000-8000-000000000002";
  const thirdId = "00000000-0000-4000-8000-000000000003";
  vi.mocked(operationId).mockReturnValueOnce(firstId).mockReturnValueOnce(secondId).mockReturnValue(thirdId);
  let consentState = "none";
  vi.mocked(memberRequest).mockImplementation(async (path: string, options?: RequestInit) => {
    if (options?.method === "POST") {
      consentState = path.endsWith("/sign") ? "valid" : "none";
      return {};
    }
    return {
      terms: { id: 1, version: "v2", body: "I agree to supervise." },
      dependents: [{ profile_id: 6, dependent_name: "Sam", consent_state: consentState, consent_valid_until: null, consents: [] }],
    };
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><GuardianConsentPanel makerspaceId={3} /></QueryClientProvider>);

  async function sign() {
    const open = await screen.findByRole("button", { name: "Read and sign" });
    await waitFor(() => expect(open).toBeEnabled());
    fireEvent.click(open);
    fireEvent.click(screen.getByLabelText(/give my consent as Sam's parent or guardian/));
    fireEvent.change(screen.getByLabelText("Type your full name to sign"), { target: { value: "Pat Young" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign consent" }));
    await screen.findByText("Consent on file");
  }
  await sign();

  const withdraw = await screen.findByRole("button", { name: "Withdraw consent" });
  await waitFor(() => expect(withdraw).toBeEnabled());
  fireEvent.click(withdraw);
  const dialog = await screen.findByRole("dialog", { name: "Withdraw guardian consent?" });
  const revokeCalls = () => vi.mocked(memberRequest).mock.calls.filter(([path]) => path.endsWith("/revoke"));
  expect(revokeCalls()).toHaveLength(0);
  fireEvent.click(within(dialog).getByRole("button", { name: "Withdraw consent" }));
  await waitFor(() => expect(revokeCalls()).toHaveLength(1));
  await screen.findByText("Consent needed");
  await sign();

  const ids = vi.mocked(memberRequest).mock.calls
    .filter(([path]) => path.endsWith("/sign"))
    .map(([, options]) => JSON.parse(String(options?.body)).operation_id);
  expect(ids).toEqual([firstId, thirdId]);
});
