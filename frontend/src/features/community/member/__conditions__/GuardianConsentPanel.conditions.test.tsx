import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest, StructuredApiError } from "../../../../lib/api";
import { communityKeys } from "../../api";
import { GuardianConsentPanel } from "../GuardianConsentPanel";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), memberRequest: vi.fn(),
}));

const page = "/member/makerspaces/3/guardian-consents";
const sign = page + "/6/sign";
const minor = { profile_id: 6, dependent_name: "Sam Young", consent_state: "none", consent_valid_until: null, consents: [] };
const terms = { id: 1, version: "v2", body: "I agree to supervise." };

beforeEach(() => { vi.mocked(memberRequest).mockReset(); });

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const result = render(<QueryClientProvider client={client}><GuardianConsentPanel makerspaceId={3} /></QueryClientProvider>);
  return { ...result, client, invalidate };
}

async function openSign() {
  fireEvent.click(await screen.findByRole("button", { name: "Read and sign" }));
  const name = screen.getByLabelText("Type your full name to sign");
  fireEvent.change(name, { target: { value: " Pat Young " } });
  expect(screen.getByRole("button", { name: "Sign consent" })).toBeDisabled();
  fireEvent.click(screen.getByLabelText("I have read this and give my consent as Sam Young's parent or guardian"));
  return name;
}

it("shows a dependent's unmet consent and withholds signing when no terms are published", async () => {
  vi.mocked(memberRequest).mockResolvedValue({ terms: null, dependents: [minor] });
  mount();
  expect(await screen.findByText("Consent needed")).toBeVisible();
  expect(screen.getByText("The space hasn't published its consent text yet, so there is nothing to sign. Ask space staff.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Read and sign" })).not.toBeInTheDocument();
  expect(memberRequest).toHaveBeenCalledExactlyOnceWith(page);
});

it.each([
  [403, "permission_denied"], [404, "module_disabled"], [404, "feature_disabled"], [404, "not_found"],
] as const)("hides dependents and controls on a %s %s page refusal", async (status, code) => {
  const error = new StructuredApiError(status, { code });
  vi.mocked(memberRequest).mockRejectedValue(error);
  const { client, container } = mount();
  await waitFor(() => expect(client.getQueryState(communityKeys.guardian(3))?.error).toMatchObject({ status, code }));
  await waitFor(() => expect(container).toBeEmptyDOMElement());
  expect(memberRequest).toHaveBeenCalledExactlyOnceWith(page);
  expect(screen.queryByText("Sam Young")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

it.each([
  [400, "consent_not_accepted", "Accept the terms and type your full name to sign.", "Accept the terms and type your full name to sign."],
  [409, "guardian_terms_missing", "The space hasn't published its guardian consent text yet. A Space Manager must publish it first.", "Raw detail"],
  [409, "operation_id_reused", "This signature belongs to a different consent record. Review the consent before trying again.", "That operation id belongs to a different record."],
  [404, "not_found", "This item doesn't exist or you can't access it.", "Not found."],
  [404, "feature_disabled", "membership.minors is turned off for this makerspace.", "membership.minors is turned off for this makerspace."],
] as const)("keeps input and explains the %s %s signature refusal without Retry", async (status, code, copy, detail) => {
  const error = new StructuredApiError(status, { code, detail });
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === page && !options) return { terms, dependents: [minor] };
    if (path === sign && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount();
  const name = await openSign();
  fireEvent.click(screen.getByRole("button", { name: "Sign consent" }));
  expect(await screen.findByText(copy)).toBeVisible();
  if (detail !== copy) expect(screen.queryByText(detail)).not.toBeInTheDocument();
  expect(error).toMatchObject({ status, code });
  expect(name).toHaveValue(" Pat Young ");
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("retries an outage with the same signature and refreshes guardian standing", async () => {
  let signing = true;
  let signed = false;
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === page && !options) return { terms, dependents: [{ ...minor, consent_state: signed ? "valid" : "none" }] };
    if (path === sign && options?.method === "POST") {
      if (signing) {
        signing = false;
        throw new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." });
      }
      signed = true;
      return {};
    }
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount();
  await openSign();
  fireEvent.click(screen.getByRole("button", { name: "Sign consent" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Consent on file")).toBeVisible();
  const calls = vi.mocked(memberRequest).mock.calls.filter(([path]) => path === sign);
  expect(calls).toHaveLength(2);
  expect(calls[0]).toEqual(calls[1]);
  const [, options] = calls[0]!;
  expect(options?.method).toBe("POST");
  expect(JSON.parse(String(options?.body))).toEqual({ signed_name: "Pat Young", accepted: true, operation_id: expect.any(String), terms_version: "v2" });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: communityKeys.guardian(3) });
});

it("cancels guardian withdrawal before a write and refreshes the dependent after confirming", async () => {
  let withdrawn = false;
  const revoke = page + "/6/revoke";
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === page && !options) return { terms, dependents: [{ ...minor, consent_state: withdrawn ? "none" : "valid" }] };
    if (path === revoke && options?.method === "POST") { withdrawn = true; return []; }
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount();
  const button = await screen.findByRole("button", { name: "Withdraw consent" });
  fireEvent.click(button);
  const dialog = within(screen.getByRole("dialog", { name: "Withdraw guardian consent?" }));
  expect(dialog.getByText("Sam Young will need current consent to take part again.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(memberRequest).not.toHaveBeenCalledWith(revoke, expect.anything());
  fireEvent.click(button);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Withdraw consent" }));
  expect(await screen.findByText("Consent needed")).toBeVisible();
  expect(vi.mocked(memberRequest).mock.calls.filter(([path]) => path === revoke)).toEqual([[revoke, { method: "POST", body: "{}" }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: communityKeys.guardian(3) });
});

// screens-07 r5 F4: a page open since version 2 signed version 3, which the guardian never saw.
it("shows a newer text and asks again before it is signed", async () => {
  let active = terms;
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === page && !options) return { terms: active, dependents: [minor] };
    if (path === sign && JSON.parse(String(options?.body)).terms_version !== active.version) throw new StructuredApiError(409, { code: "guardian_terms_changed" });
    if (path === sign) return {};
    throw new Error("Unexpected request: " + path);
  });
  mount();
  const name = await openSign();
  active = { id: 2, version: "v3", body: "I agree to be there every time." };
  fireEvent.click(screen.getByRole("button", { name: "Sign consent" }));
  expect(await screen.findByText("I agree to be there every time.")).toBeVisible();
  expect(screen.getByText("The consent text has changed, so nothing was signed. Read the new text, then accept it again.")).toBeVisible();
  expect(name).toHaveValue(" Pat Young ");
  expect(screen.getByRole("checkbox")).not.toBeChecked();
  expect(screen.getByRole("button", { name: "Sign consent" })).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Sign consent" }));
  await waitFor(() => expect(vi.mocked(memberRequest).mock.calls.filter(([path]) => path === sign)).toHaveLength(2));
  const [first, second] = vi.mocked(memberRequest).mock.calls.filter(([path]) => path === sign).map(([, options]) => JSON.parse(String(options?.body)));
  expect([first.terms_version, second.terms_version]).toEqual(["v2", "v3"]);
  expect(second.operation_id).not.toBe(first.operation_id);
});

it("takes the tick away when a newer text arrives by itself", async () => {
  let active = terms;
  vi.mocked(memberRequest).mockImplementation(async () => ({ terms: active, dependents: [minor] }));
  const { client } = mount();
  await openSign();
  expect(screen.getByRole("checkbox")).toBeChecked();
  active = { id: 2, version: "v3", body: "I agree to be there every time." };
  await client.invalidateQueries({ queryKey: communityKeys.guardian(3) });
  expect(await screen.findByText("I agree to be there every time.")).toBeVisible();
  expect(screen.getByRole("checkbox")).not.toBeChecked();
});
