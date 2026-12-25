import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../lib/api";
import { communityKeys, type MinorProfile } from "../../api";
import { GuardianTermsPanel } from "../GuardianTermsPanel";
import { MinorConsentHistory } from "../MinorConsentHistory";
import { DeskConsentDialog, RecordMinorDialog } from "../MinorDialogs";
import { MinorsDesk } from "../MinorsDesk";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(),
}));

const admin = "/admin/makerspaces/3";
const roster = admin + "/minors?page=1";
const terms = admin + "/guardian-terms";
const record = admin + "/minors";
const clear = record + "/6/clear";
const history = record + "/6/consents";
const revoke = admin + "/guardian-consents/27/revoke";
const minor: MinorProfile = {
  id: 6, user_id: 40, user_name: "Sam Young", age: 14, declared_under_age: false, guardian_user_id: null,
  guardian_name: "Pat Young", guardian_email: "pat@example.org", guardian_phone: "555123456",
  consent_state: "valid", consent_valid_until: "2027-10-01T00:00:00Z", consent_terms_version: "v1",
  current_consent_id: 27, current_consent_version: "v1", current_consent_signed_at: "2026-10-01T09:00:00Z",
  cleared_at: null, created_at: "2026-10-01T00:00:00Z",
};
const signed = { id: 27, terms_version: "v1", method: "staff_recorded", signed_at: "2026-10-01T09:00:00Z",
  valid_until: "2027-10-01T00:00:00Z", revoked_at: null, is_live: true, signer: "Pat Young",
  recorded_by_name: "Desk Staff", revoked_by_name: "" };

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

/** The guardian-terms dry run (decision 2093) posts `dry_run: true` and writes nothing. */
const dryRun = (options?: RequestInit) => options?.method === "POST" && JSON.parse(String(options.body)).dry_run === true;
const writes = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method && !dryRun(options));

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, invalidate };
}

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "feature_disabled", "membership.minors is turned off for this makerspace.", "membership.minors is turned off for this makerspace."],
] as const)("keeps the %s %s roster refusal free of minor PII and actions", async (status, code, detail, copy) => {
  const error = new StructuredApiError(status, { code, detail });
  vi.mocked(staffRequest).mockRejectedValue(error);
  mount(<MinorsDesk makerspaceId={3} canManageMakerspace={false} />);
  expect(await screen.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(roster);
  for (const value of [minor.user_name, minor.guardian_name, minor.guardian_email, minor.guardian_phone]) {
    expect(screen.queryByText(value, { exact: false })).not.toBeInTheDocument();
  }
  expect(screen.queryByRole("button", { name: "Record a minor" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Consent history" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

it("removes previously loaded minor PII after the roster loses permission", async () => {
  let denied = false;
  const error = new StructuredApiError(403, { code: "permission_denied", detail: "You do not have permission to perform this action." });
  vi.mocked(staffRequest).mockImplementation(async (path) => {
    if (path === terms) return [];
    if (path === roster) {
      if (denied) throw error;
      return { count: 1, results: [minor] };
    }
    throw new Error("Unexpected request: " + path);
  });
  const { client } = mount(<MinorsDesk makerspaceId={3} canManageMakerspace={false} />);
  expect(await screen.findByText(minor.user_name)).toBeVisible();
  expect(screen.getByText("pat@example.org · 555123456")).toBeVisible();
  denied = true;
  await client.invalidateQueries({ queryKey: communityKeys.minors(3, 1) });
  expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByText(minor.user_name)).not.toBeInTheDocument();
  expect(screen.queryByText(/pat@example\.org/)).not.toBeInTheDocument();
  expect(screen.queryByText(/555123456/)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Record desk signature" })).not.toBeInTheDocument();
});

it("confirms clearing a minor, cancels without writing and refreshes after one clear", async () => {
  let cleared = false;
  let resolve: () => void = () => { throw new Error("Clear has not started"); };
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === terms && !options) return [];
    if (path === roster && !options) return { count: 1, results: [cleared ? { ...minor, cleared_at: "2026-12-03" } : minor] };
    if (path === clear && options?.method === "POST") return new Promise((done) => {
      resolve = () => { cleared = true; done({}); };
    });
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount(<MinorsDesk makerspaceId={3} canManageMakerspace={false} />);
  const action = await screen.findByRole("button", { name: "No longer a minor" });
  fireEvent.click(action);
  const dialog = within(screen.getByRole("dialog", { name: "No longer a minor" }));
  expect(dialog.getByText("This person will no longer be subject to the minor rules. Their consent history will stay on record.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([]);
  fireEvent.click(action);
  const confirm = within(screen.getByRole("dialog")).getByRole("button", { name: "No longer a minor" });
  fireEvent.click(confirm);
  await waitFor(() => expect(confirm).toBeDisabled());
  fireEvent.click(confirm);
  expect(vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([[clear, { method: "POST", body: "{}" }]]);
  resolve();
  expect(await screen.findByText("No longer a minor")).toBeVisible();
  expect(screen.getByRole("button", { name: "Consent history" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Record desk signature" })).not.toBeInTheDocument();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: communityKeys.all(3) });
});

it("keeps consent history private if its read is concealed", async () => {
  const error = new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  vi.mocked(staffRequest).mockRejectedValue(error);
  mount(<MinorConsentHistory makerspaceId={3} profileId={6} />);
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(error).toMatchObject({ status: 404, code: "not_found" });
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(history);
  expect(screen.queryByRole("button", { name: "Revoke" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

it("cancels history revocation without writing and refreshes after confirmation", async () => {
  let withdrawn = false;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === history && !options) return [withdrawn ? { ...signed, revoked_at: "2026-12-03T00:00:00Z", is_live: false } : signed];
    if (path === revoke && options?.method === "POST") { withdrawn = true; return {}; }
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount(<MinorConsentHistory makerspaceId={3} profileId={6} />);
  const action = await screen.findByRole("button", { name: "Revoke" });
  fireEvent.click(action);
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText("The minor is refused again until a guardian signs a new consent. The revoked consent stays in the history.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([]);
  fireEvent.click(action);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Revoke consent" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Revoke" })).not.toBeInTheDocument());
  expect(vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method)).toEqual([[revoke, { method: "POST", body: "{}" }]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: communityKeys.all(3) });
});

it("does not show a publish form to staff who can only read guardian terms", async () => {
  vi.mocked(staffRequest).mockResolvedValue([]);
  mount(<GuardianTermsPanel makerspaceId={3} canPublish={false} />);
  expect(await screen.findByText("No consent text is published, so no guardian can sign yet.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Publish consent text" })).not.toBeInTheDocument();
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(terms);
});

it("publishes exactly one new terms version while pending and refreshes after success", async () => {
  let published = false;
  let resolve: () => void = () => { throw new Error("Publish has not started"); };
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path !== terms) throw new Error("Unexpected request: " + path);
    if (!options) return published ? [{ id: 1, version: "v2", body: "I agree.", is_active: true, created_at: "2026-12-03" }] : [];
    if (dryRun(options)) return { consents_lapsing: 0, guardians_emailed: 2 };
    return new Promise((done) => { resolve = () => { published = true; done({}); }; });
  });
  const { invalidate } = mount(<GuardianTermsPanel makerspaceId={3} canPublish />);
  const version = screen.getByLabelText("New version name");
  fireEvent.change(version, { target: { value: " v2 " } });
  fireEvent.change(screen.getByLabelText("Consent text"), { target: { value: " I agree. " } });
  fireEvent.click(screen.getByRole("button", { name: "Publish consent text" }));
  // Publishing asks guardians to sign again, so it is confirmed first and nothing is written before that
  // (the server's dry run only counts who is affected).
  expect(await screen.findByRole("dialog", { name: "Publish guardian consent text?" })).toBeVisible();
  expect(screen.getByText("This publishes the consent text for guardians to sign. 2 guardians will be emailed and asked to sign the new text.")).toBeVisible();
  expect(writes()).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Publish new version" }));
  const pending = await screen.findByRole("button", { name: "Publishing…" });
  expect(pending).toBeDisabled();
  fireEvent.submit(pending.closest("form")!);
  expect(writes()).toEqual([[terms, {
    method: "POST", body: JSON.stringify({ version: "v2", body: "I agree." }),
  }]]);
  resolve();
  expect(await screen.findByText("I agree.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: communityKeys.all(3) });
});

it("states the server's count of lapsing consents and e-mailed guardians before publishing over active text", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === terms && !options) return [{ id: 1, version: "v1", body: "I consent.", is_active: true, created_at: "2026-10-01T00:00:00Z", superseded_at: null }];
    if (path === terms && dryRun(options)) return { consents_lapsing: 5, guardians_emailed: 1 };
    throw new Error("Unexpected request: " + path);
  });
  mount(<GuardianTermsPanel makerspaceId={3} canPublish />);
  fireEvent.change(await screen.findByLabelText("New version name"), { target: { value: "v2" } });
  fireEvent.change(screen.getByLabelText("Consent text"), { target: { value: "I agree." } });
  fireEvent.click(screen.getByRole("button", { name: "Publish consent text" }));
  const dialog = await screen.findByRole("dialog", { name: "Publish guardian consent text?" });
  expect(within(dialog).getByText("5 minors' current consents will expire. 1 guardian will be emailed and asked to sign the new text.")).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith(terms, { method: "POST", body: JSON.stringify({ version: "v2", body: "I agree.", dry_run: true }) });
  expect(writes()).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(writes()).toEqual([]);
});

it("puts a duplicate guardian terms version on the version field and preserves the draft", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === terms && !options) return [];
    if (path === terms && options?.method === "POST") throw new StructuredApiError(400, { version: ["This version already exists."] });
    throw new Error("Unexpected request: " + path);
  });
  mount(<GuardianTermsPanel makerspaceId={3} canPublish />);
  const version = screen.getByLabelText("New version name");
  fireEvent.change(version, { target: { value: "v2" } });
  fireEvent.change(screen.getByLabelText("Consent text"), { target: { value: "I agree." } });
  fireEvent.click(screen.getByRole("button", { name: "Publish consent text" }));
  // The dry run already refuses a taken version, so the confirmation never opens.
  expect(await screen.findByText("This version already exists.")).toBeVisible();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(version).toHaveAttribute("aria-invalid", "true");
  expect(version).toHaveValue("v2");
  expect(screen.getByLabelText("Consent text")).toHaveValue("I agree.");
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

it("preserves the minor record inputs and places a refused birth date on its field", async () => {
  vi.mocked(staffRequest).mockRejectedValue(new StructuredApiError(400, {
    date_of_birth: ["This person is not under the age of majority here."],
  }));
  const saved = vi.fn();
  mount(<RecordMinorDialog makerspaceId={3} onClose={vi.fn()} onSaved={saved} />);
  const birth = screen.getByLabelText("Date of birth");
  fireEvent.change(screen.getByLabelText("Their e-mail or account number"), { target: { value: "40" } });
  fireEvent.change(birth, { target: { value: "1999-11-01" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("This person is not under the age of majority here.")).toBeVisible();
  expect(birth).toHaveAttribute("aria-invalid", "true");
  expect(birth).toHaveValue("1999-11-01");
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(record, { method: "POST", body: JSON.stringify({
    user_id: 40, date_of_birth: "1999-11-01",
  }) });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(saved).not.toHaveBeenCalled();
});

it("requires the desk attestation and explains why missing guardian terms prevent signing", async () => {
  const error = new StructuredApiError(409, { code: "guardian_terms_missing" });
  vi.mocked(staffRequest).mockImplementation(async (path) => { if (path === terms) return []; throw error; });
  const saved = vi.fn();
  mount(<DeskConsentDialog makerspaceId={3} minor={minor} onClose={vi.fn()} onSaved={saved} />);
  expect(screen.getByRole("button", { name: "Record signature" })).toBeDisabled();
  await waitFor(() => expect(screen.getByLabelText("The guardian read and accepted the current consent text")).toBeEnabled());
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(terms);
  fireEvent.click(screen.getByLabelText("The guardian read and accepted the current consent text"));
  fireEvent.click(screen.getByRole("button", { name: "Record signature" }));
  expect(await screen.findByText("The space hasn't published its guardian consent text yet. A Space Manager must publish it first.")).toBeVisible();
  expect(error).toMatchObject({ status: 409, code: "guardian_terms_missing" });
  expect(staffRequest).toHaveBeenCalledTimes(2);
  const [path, options] = vi.mocked(staffRequest).mock.calls[1]!;
  expect(path).toBe(history);
  expect(options?.method).toBe("POST");
  expect(JSON.parse(String(options?.body))).toEqual({ signed_name: "Pat Young", accepted: true, operation_id: expect.any(String) });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(saved).not.toHaveBeenCalled();
});

it("records a desk signature, then confirms undo against that exact consent ID", async () => {
  const unsigned = { ...minor, consent_state: "none", current_consent_id: null, current_consent_version: null };
  let current = false;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === terms && !options) return [];
    if (path === roster && !options) return { count: 1, results: [current ? minor : unsigned] };
    if (path === history && options?.method === "POST") { current = true; return signed; }
    if (path === revoke && options?.method === "POST") { current = false; return { ...signed, revoked_at: "2026-12-03" }; }
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount(<MinorsDesk makerspaceId={3} canManageMakerspace={false} />);
  expect(await screen.findByText("Consent needed")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Record desk signature" }));
  const signing = within(screen.getByRole("dialog"));
  await waitFor(() => expect(signing.getByRole("checkbox")).toBeEnabled());
  fireEvent.click(signing.getByLabelText("The guardian read and accepted the current consent text"));
  fireEvent.click(signing.getByRole("button", { name: "Record signature" }));
  const undo = await screen.findByRole("button", { name: "Undo: revoke this consent" });
  const signCalls = vi.mocked(staffRequest).mock.calls.filter(([path, options]) => path === history && options?.method === "POST");
  expect(signCalls).toHaveLength(1);
  expect(JSON.parse(String(signCalls[0]?.[1]?.body))).toEqual({ signed_name: "Pat Young", accepted: true, operation_id: expect.any(String) });
  fireEvent.click(undo);
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText("The minor is refused again until a guardian signs a new consent. The revoked consent stays in the history.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(staffRequest).not.toHaveBeenCalledWith(revoke, expect.anything());
  fireEvent.click(undo);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Revoke consent" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Undo: revoke this consent" })).not.toBeInTheDocument());
  expect(await screen.findByText("Consent needed")).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith(revoke, { method: "POST", body: "{}" });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: communityKeys.all(3) });
});

it("keeps both guardian terms fields after a concurrent publish refusal", async () => {
  const error = new StructuredApiError(409, { code: "guardian_terms_conflict", detail: "Another publish of the guardian terms just completed. Reload and try again." });
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === terms && !options) return [];
    if (path === terms && dryRun(options)) return { consents_lapsing: 0, guardians_emailed: 0 };
    if (path === terms && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount(<GuardianTermsPanel makerspaceId={3} canPublish />);
  const version = screen.getByLabelText("New version name");
  const body = screen.getByLabelText("Consent text");
  fireEvent.change(version, { target: { value: "v2" } });
  fireEvent.change(body, { target: { value: "I agree." } });
  fireEvent.click(screen.getByRole("button", { name: "Publish consent text" }));
  fireEvent.click(await screen.findByRole("button", { name: "Publish new version" }));
  expect(await screen.findByText("Another publish of the guardian terms just completed. Reload and try again.")).toBeVisible();
  expect(error).toMatchObject({ status: 409, code: "guardian_terms_conflict" });
  expect(version).toHaveValue("v2");
  expect(body).toHaveValue("I agree.");
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});
