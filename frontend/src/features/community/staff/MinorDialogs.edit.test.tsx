import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { MinorsDesk } from "./MinorsDesk";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));

const minor = { id: 6, record_version: undefined as string | undefined, guardian_refused: false, user_id: 40, user_name: "Sam Young", age: 14, declared_under_age: false, guardian_user_id: null as number | null,
  guardian_account_name: "", guardian_account_email: "", guardian_name: "Pat Young", guardian_email: "pat@example.org", guardian_phone: "555 0100", consent_state: "valid",
  consent_valid_until: "2027-10-01T00:00:00Z", consent_terms_version: "v1", current_consent_id: 27 as number | null, current_consent_version: "v1", current_consent_signer: "",
  current_consent_signed_at: "2026-10-01T09:00:00Z", cleared_at: null, created_at: "2026-11-01T00:00:00Z" };

async function openEdit(changes: Partial<typeof minor> = {}) {
  vi.mocked(staffRequest).mockImplementation(async (path: string) => path.includes("/minors?")
    ? { count: 1, next: null, previous: null, results: [{ ...minor, ...changes }] } : path.endsWith("/guardian-terms") ? [] : {});
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MinorsDesk makerspaceId={3} canManageMakerspace /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Edit record" }));
  return screen.findByRole("dialog", { name: "Edit the record of Sam Young" });
}
const posted = async () => {
  const find = () => vi.mocked(staffRequest).mock.calls.find(([path, options]) => String(path).endsWith("/minors") && options?.method === "POST");
  await waitFor(() => expect(find()).toBeTruthy());
  return JSON.parse(find()![1]!.body as string);
};
beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

// screens-07 F1: the only way to correct a birth date used to send three blank guardian fields.
it("corrects a birth date without touching the guardian", async () => {
  const dialog = await openEdit();
  expect(within(dialog).getByLabelText("Guardian's name")).toHaveValue("Pat Young");
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.change(within(dialog).getByLabelText("Date of birth"), { target: { value: "2012-03-01" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await posted()).toEqual({ user_id: 40, date_of_birth: "2012-03-01" });
});

// screens-07 r6 F1: a detail added step by step carried a signature to somebody else, so each one is asked about.
const nobody = { guardian_name: "", guardian_email: "", guardian_phone: "" };
it.each([
  ["nobody, a phone", nobody, "Guardian's phone", "555 0199"], ["nobody, a name", nobody, "Guardian's name", "Lee Other"],
  ["a phone, an e-mail", { ...nobody, guardian_phone: "555 0100" }, "Guardian's e-mail", "lee@example.org"],
  ["an e-mail, a name", { ...nobody, guardian_email: "pat@example.org" }, "Guardian's name", "Lee Other"],
  ["a connected account, a phone", { guardian_user_id: 5, guardian_account_name: "Ada Account", guardian_account_email: "pat@example.org", guardian_phone: "" }, "Guardian's phone", "555 0199"],
])("asks about an added detail once somebody signed (%s)", async (_who, changes, label, value) => {
  const dialog = await openEdit({ ...changes, current_consent_signer: "Pat Young" });
  fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
  expect(within(dialog).getByText("Is this the same guardian?")).toBeVisible();
  expect(within(dialog).getByText("Pat Young signed the consent on file.")).toBeVisible();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
});

it("does not ask when the added name is the one written as the signature, or nobody has signed", async () => {
  const dialog = await openEdit({ ...nobody, current_consent_signer: "Pat Young" });
  fireEvent.change(within(dialog).getByLabelText("Guardian's name"), { target: { value: "pat young" } });
  expect(within(dialog).queryByText("Is this the same guardian?")).toBeNull();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeEnabled();
});

it("keeps the linked guardian account when only the phone is cleared", async () => {
  const dialog = await openEdit({ guardian_user_id: 5, guardian_account_name: "Ada Account", guardian_name: "" });
  expect(within(dialog).getByLabelText("Guardian's name")).toHaveValue("Ada Account");
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await posted()).toEqual({ user_id: 40, guardian_phone: "", guardian_user_id: 5 });
});

it("removes a guardian only through its own confirmed action", async () => {
  const dialog = await openEdit();
  fireEvent.change(within(dialog).getByLabelText("Guardian's name"), { target: { value: "" } });
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Remove guardian" }));
  const confirm = await screen.findByRole("dialog", { name: "Remove the guardian of Sam Young?" });
  fireEvent.click(within(confirm).getByRole("button", { name: "Remove guardian" }));
  expect(await posted()).toEqual({ user_id: 40, remove_guardian: true });
});

// screens-07 r2 F3: the old contact stayed under the new name without a word when no consent was on file.
it("takes the old contact away when another guardian is named, with or without a consent on file", async () => {
  const dialog = await openEdit({ consent_state: "none", current_consent_id: null });
  fireEvent.change(within(dialog).getByLabelText("Guardian's name"), { target: { value: "Lee Other" } });
  fireEvent.click(within(dialog).getByLabelText("No, this is another person"));
  expect(within(dialog).getByLabelText("Guardian's e-mail")).toHaveValue("");
  expect(within(dialog).getByLabelText("Guardian's phone")).toHaveValue("");
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await posted()).toEqual({ user_id: 40, guardian_change: "another_person", guardian_name: "Lee Other", guardian_email: "", guardian_phone: "" });
});

// screens-07 r5 F2 (decision 2324): a corrected spelling ended the consent and disconnected the account.
it.each([
  ["Guardian's name", "Pat Yong", {}, { guardian_name: "Pat Yong" }],
  ["Guardian's name", "Pat Yong", { guardian_user_id: 5, guardian_account_name: "Ada Account", guardian_account_email: "pat@example.org" }, { guardian_name: "Pat Yong" }],
  ["Guardian's phone", "555 0199", {}, { guardian_phone: "555 0199", guardian_name: "Pat Young" }],
  ["Guardian's e-mail", "pat.l@example.org", {}, { guardian_email: "pat.l@example.org", guardian_name: "Pat Young" }],
])("asks whether a changed detail is still the same person's (%s, %s)", async (label, value, changes, sent) => {
  const dialog = await openEdit(changes);
  fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
  expect(within(dialog).queryByText(/disconnected|Saving ends/)).toBeNull();
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await posted()).toEqual({ user_id: 40, guardian_change: "correction", ...sent });
});

it("does not ask when nobody has signed yet or the name is the connected account's own", async () => {
  const dialog = await openEdit({ guardian_user_id: 5, guardian_account_name: "Ada Account", guardian_account_email: "pat@example.org", guardian_phone: "", consent_state: "none", current_consent_id: null });
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "555 0199" } });
  fireEvent.change(within(dialog).getByLabelText("Guardian's name"), { target: { value: "Ada Account" } });
  expect(within(dialog).queryByText("Is this the same guardian?")).toBeNull();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeEnabled();
});

it("needs somebody to be named as the other person", async () => {
  const dialog = await openEdit();
  email(dialog, "lee@example.org");
  fireEvent.click(within(dialog).getByLabelText("No, this is another person"));
  email(dialog, "");
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "555 0199" } });
  expect(within(dialog).getByLabelText("Guardian's name")).toHaveValue("");
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeEnabled();
});

// screens-07 r2 F1: the dialog promised online signing and nothing ever happened.
it.each([[true, /We sent new@example.org a link to sign the consent online/], [false, /no link could be sent to new@example.org/]])(
  "says after saving whether the guardian got a link (%s)", async (sent, text) => {
    const dialog = await openEdit({ consent_state: "none", current_consent_id: null });
    const list = vi.mocked(staffRequest).getMockImplementation()!;
    vi.mocked(staffRequest).mockImplementation(async (path, options) => options?.method === "POST"
      ? { ...minor, consent_state: "none", guardian_email: "new@example.org", guardian_link_sent: sent } : list(path, options));
    fireEvent.change(within(dialog).getByLabelText("Guardian's e-mail"), { target: { value: "new@example.org" } });
    fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    expect(await screen.findByText(text)).toBeVisible();
  });

// screens-07 r3 F1 (decision 2291): a stranger connected through a typo stayed the guardian after the correction.
const connected = { guardian_user_id: 5, guardian_account_name: "Ada Account", guardian_account_email: "pat@example.org" };
const email = (dialog: HTMLElement, value: string) => fireEvent.change(within(dialog).getByLabelText("Guardian's e-mail"), { target: { value } });

it("shows whose account is connected, in the row and in the dialog", async () => {
  const dialog = await openEdit(connected);
  expect(screen.getByText("Signs with the account of Ada Account (pat@example.org)")).toBeInTheDocument();
  expect(within(dialog).getByText("This guardian signs with the account of Ada Account.")).toBeVisible();
});

it("asks whether a new address is a correction and warns that the wrong account is disconnected", async () => {
  const dialog = await openEdit(connected);
  email(dialog, "pat.l@example.org");
  const save = within(dialog).getByRole("button", { name: "Save" });
  expect(save).toBeDisabled();
  fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
  expect(within(dialog).getByText("The account of Ada Account will be disconnected.")).toBeVisible();
  fireEvent.click(save);
  expect(await posted()).toEqual({ user_id: 40, guardian_email: "pat.l@example.org", guardian_user_id: 5, guardian_change: "correction" });
});

it("starts another guardian without the previous one's name and phone", async () => {
  const dialog = await openEdit(connected);
  email(dialog, "lee@example.org");
  fireEvent.click(within(dialog).getByLabelText("No, this is another person"));
  expect(within(dialog).getByText("Saving ends any consent on file.")).toBeVisible();
  expect(within(dialog).getByLabelText("Guardian's name")).toHaveValue("");
  fireEvent.change(within(dialog).getByLabelText("Guardian's name"), { target: { value: "Lee Other" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await posted()).toEqual({ user_id: 40, guardian_change: "another_person", guardian_name: "Lee Other", guardian_email: "lee@example.org", guardian_phone: "" });
});

it("gives the previous guardian's details back when the address or the answer changes back", async () => {
  const dialog = await openEdit(connected);
  email(dialog, "lee@example.org");
  fireEvent.click(within(dialog).getByLabelText("No, this is another person"));
  email(dialog, "pat@example.org");
  expect(within(dialog).queryByText("Is this the same guardian?")).toBeNull();
  expect(within(dialog).getByLabelText("Guardian's name")).toHaveValue("Pat Young");
  expect(within(dialog).getByLabelText("Guardian's phone")).toHaveValue("555 0100");
});

it("does not ask when the new address is the connected account's own", async () => {
  const dialog = await openEdit({ ...connected, guardian_email: "typo@example.org" });
  email(dialog, "pat@example.org");
  expect(within(dialog).queryByText("Is this the same guardian?")).toBeNull();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeEnabled();
});

it("opens the one record a notice links to and can show everyone again", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path: string) => path.includes("/minors?") ? { count: 1, next: null, previous: null, results: [minor] } : []);
  const all = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><MinorsDesk makerspaceId={3} canManageMakerspace only={6} onShowAll={all} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Show all minors" }));
  expect(vi.mocked(staffRequest).mock.calls.some(([path]) => String(path).endsWith("/minors?page=1&id=6"))).toBe(true);
  expect(all).toHaveBeenCalled();
});

// screens-07 r4 F4: a family shares a phone, so a new number or a name next to only a phone is asked about.
const byPhone = { guardian_name: "", guardian_email: "" };
it.each([["Guardian's phone", "555 0199", "guardian_phone"], ["Guardian's name", "Lee Other", "guardian_name"]])(
  "asks whose change it is when only a phone is on record (%s)", async (label, value, field) => {
    const dialog = await openEdit(byPhone);
    const save = within(dialog).getByRole("button", { name: "Save" });
    fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
    expect(save).toBeDisabled();
    fireEvent.click(within(dialog).getByLabelText("No, this is another person"));
    expect(within(dialog).getByText("Saving ends any consent on file.")).toBeVisible();
    fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
    expect(within(dialog).queryByText(/Saving ends/)).toBeNull();
    fireEvent.click(save);
    expect(await posted()).toEqual(expect.objectContaining({ user_id: 40, [field]: value, guardian_change: "correction" }));
  });

it("does not ask when the same number is written otherwise", async () => {
  const dialog = await openEdit(byPhone);
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "555-0100" } });
  expect(within(dialog).queryByText("Is this the same guardian?")).toBeNull();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeEnabled();
});

it("asks who an unnamed guardian's new e-mail belongs to before saving", async () => {
  const dialog = await openEdit({ guardian_name: "", guardian_phone: "" });
  email(dialog, "lee@example.org");
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.click(within(dialog).getByLabelText("No, this is another person"));
  expect(within(dialog).getByText("Saving ends any consent on file.")).toBeVisible();
});

// screens-07 r3 F3: a lost or expired link could only be replaced by changing the record for show.
it("sends the guardian's link again and says whether it went out", async () => {
  await openEdit({ consent_state: "none", current_consent_id: null });
  const list = vi.mocked(staffRequest).getMockImplementation()!;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => String(path).endsWith("/minors/6/guardian-link")
    ? { ...minor, consent_state: "none", guardian_link_sent: true } : list(path, options));
  fireEvent.click(screen.getByRole("button", { name: "Send link again", hidden: true }));
  expect(await screen.findByText(/We sent pat@example.org a link/)).toBeInTheDocument();
});

it.each([["a consent is on file", {}], ["an account is connected", { ...connected, consent_state: "none" }], ["no e-mail is recorded", { consent_state: "none", guardian_email: "" }]])(
  "offers no link when %s", async (_why, changes) => {
    await openEdit(changes);
    expect(screen.queryByRole("button", { name: "Send link again", hidden: true })).toBeNull();
  });

// screens-07 r6 F2: nobody could ask a connected guardian again after the consent had ended.
it.each([[true, "We asked the guardian of Sam Young to sign the consent again."], [false, "The guardian of Sam Young could not be asked. Record their signature at the desk."]])(
  "asks a connected guardian to sign again (%s)", async (asked, text) => {
    await openEdit({ ...connected, consent_state: "none", current_consent_id: null, record_version: "5.now" });
    const list = vi.mocked(staffRequest).getMockImplementation()!;
    vi.mocked(staffRequest).mockImplementation(async (path, options) => String(path).endsWith("/minors/6/guardian-link")
      ? { ...minor, ...connected, consent_state: "none", guardian_asked: asked } : list(path, options));
    fireEvent.click(screen.getByRole("button", { name: "Ask the guardian to sign again", hidden: true }));
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(bodies("/minors/6/guardian-link")).toEqual([{ record_version: "5.now" }]);
  });

it.each([["the consent is on file", {}], ["they said they are not the guardian", { consent_state: "none", guardian_refused: true }]])(
  "does not offer to ask a connected guardian when %s", async (_why, changes) => {
    await openEdit({ ...connected, ...changes });
    expect(screen.queryByRole("button", { name: "Ask the guardian to sign again", hidden: true })).toBeNull();
  });

// screens-07 r4 F1: a dialog open for too long connected a removed guardian again, or put the previous one back.
const refuse = (current: object, path = "/minors", code = "stale_minor_version") => {
  const list = vi.mocked(staffRequest).getMockImplementation()!;
  let refused = false;
  vi.mocked(staffRequest).mockImplementation(async (url, options) => {
    if (options?.method !== "POST" || !String(url).endsWith(path) || refused) return list(url, options);
    refused = true;
    throw new StructuredApiError(409, { code, detail: "Changed.", current: { ...minor, ...current } });
  });
};
const bodies = (path: string) => vi.mocked(staffRequest).mock.calls.filter(([url, options]) => String(url).endsWith(path) && options?.method === "POST")
  .map(([, options]) => JSON.parse(options!.body as string));

it("keeps what was typed and goes on from the current record after someone else saved first", async () => {
  const dialog = await openEdit({ ...connected, record_version: "5.old" });
  refuse({ record_version: "0.new", guardian_email: "pat.l@example.org" });
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "555 0199" } });
  fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await within(dialog).findByText("Someone else changed this record, so nothing was saved.")).toBeVisible();
  expect(within(dialog).getByLabelText("Guardian's phone")).toHaveValue("555 0199");
  expect(within(dialog).getByLabelText("Guardian's e-mail")).toHaveValue("pat.l@example.org");
  fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(bodies("/minors")).toHaveLength(2));
  expect(bodies("/minors")).toEqual([
    { user_id: 40, record_version: "5.old", guardian_phone: "555 0199", guardian_user_id: 5, guardian_change: "correction" },
    { user_id: 40, record_version: "0.new", guardian_phone: "555 0199", guardian_name: "Pat Young", guardian_change: "correction" }]);
});

it("asks again before a desk signature is recorded for a guardian who was replaced meanwhile", async () => {
  await openEdit({ record_version: "0.old" });
  fireEvent.click(screen.getByRole("button", { name: "Record desk signature", hidden: true }));
  const desk = await screen.findByRole("dialog", { name: "Desk signature for Sam Young" });
  refuse({ record_version: "0.new", guardian_name: "Lee Other" }, "/minors/6/consents");
  await waitFor(() => expect(within(desk).getByRole("checkbox")).toBeEnabled());
  fireEvent.click(within(desk).getByRole("checkbox"));
  fireEvent.click(within(desk).getByRole("button", { name: "Record signature" }));
  expect(await within(desk).findByText("Someone else changed this record, so nothing was saved.")).toBeVisible();
  expect(within(desk).getByLabelText("Guardian's full name as signed")).toHaveValue("Lee Other");
  expect(within(desk).getByRole("button", { name: "Record signature" })).toBeDisabled();
  expect(bodies("/minors/6/consents")[0].record_version).toBe("0.old");
});

// screens-07 r4 F2 (decision 2313): the address of someone who said "not me" was asked again about a child.
it("offers no link to an address whose owner is not the guardian", async () => {
  await openEdit({ consent_state: "none", current_consent_id: null, guardian_refused: true });
  expect(screen.getByText(/This person said they are not the guardian/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Send link again", hidden: true })).toBeNull();
});

// screens-07 r6 F3: a link was promised although a desk signature was still valid, and nothing said so afterwards.
it("promises a link only when no consent is on file, and says why none was sent", async () => {
  const dialog = await openEdit(connected);
  const list = vi.mocked(staffRequest).getMockImplementation()!;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => options?.method === "POST"
    ? { ...minor, guardian_email: "pat.l@example.org", guardian_link_sent: false } : list(path, options));
  email(dialog, "pat.l@example.org");
  fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
  expect(within(dialog).getByText("Any consent that account signed ends. We send a link to the new address when no consent is on file.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Sam Young is saved. No link was sent, because a consent is on file.")).toBeVisible();
});

it("says that a typed birth date replaces the recorded one", async () => {
  const dialog = await openEdit();
  expect(within(dialog).queryByText(/This replaces the recorded date/)).toBeNull();
  fireEvent.change(within(dialog).getByLabelText("Date of birth"), { target: { value: "2012-03-01" } });
  expect(within(dialog).getByText(/This replaces the recorded date/)).toBeVisible();
});

it("says nothing about a link after a save that had none to send", async () => {
  const dialog = await openEdit({ consent_state: "none", current_consent_id: null });
  const list = vi.mocked(staffRequest).getMockImplementation()!;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => options?.method === "POST" ? { ...minor, consent_state: "none" } : list(path, options));
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "555 0199" } });
  fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.queryByText(/no link could be sent/)).toBeNull();
});

// screens-07 r5 F1: recording somebody who has a record replaced the guardian without a word.
async function recordAgain(current: object, typed: Record<string, string>) {
  await openEdit();
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Record a minor" }));
  const dialog = await screen.findByRole("dialog", { name: "Record a minor" });
  refuse({ record_version: "0.now", ...current }, "/minors", "minor_already_recorded");
  for (const [label, value] of Object.entries({ "Their e-mail or account number": "40", ...typed })) fireEvent.change(within(dialog).getByLabelText(label), { target: { value } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  return screen.findByRole("dialog", { name: "Edit the record of Sam Young" });
}

it("goes on as an edit of the current record when the person is already recorded", async () => {
  const dialog = await recordAgain({}, { "Date of birth": "2012-03-01", "Guardian's e-mail": "lee@example.org" });
  expect(within(dialog).getByText("Sam Young is already recorded. This is the current record.")).toBeVisible();
  expect(within(dialog).getByText(/The record now says: Age 14 · Guardian: Pat Young · pat@example.org · 555 0100\./)).toBeVisible();
  expect(within(dialog).getByText("This replaces the recorded date. Only the age is shown afterwards.")).toBeVisible();
  expect(within(dialog).getByLabelText("Guardian's name")).toHaveValue("Pat Young");
  expect(within(dialog).getByLabelText("Guardian's e-mail")).toHaveValue("lee@example.org");
  expect(within(dialog).getByText("Is this the same guardian?")).toBeVisible();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.click(within(dialog).getByLabelText("No, this is another person"));
  fireEvent.change(within(dialog).getByLabelText("Guardian's name"), { target: { value: "Lee Other" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(bodies("/minors")).toHaveLength(2));
  expect(bodies("/minors")).toEqual([
    { user_id: 40, date_of_birth: "2012-03-01", guardian_email: "lee@example.org" },
    { user_id: 40, record_version: "0.now", date_of_birth: "2012-03-01", guardian_change: "another_person", guardian_name: "Lee Other", guardian_email: "lee@example.org", guardian_phone: "" }]);
});

it("does not put a bare under-age tick in place of a recorded birth date", async () => {
  await openEdit();
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Record a minor" }));
  refuse({ record_version: "0.now" }, "/minors", "minor_already_recorded");
  fireEvent.change(screen.getByLabelText("Their e-mail or account number"), { target: { value: "40" } });
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  const dialog = await screen.findByRole("dialog", { name: "Edit the record of Sam Young" });
  expect(within(dialog).getByRole("checkbox")).not.toBeChecked();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
});

it("records somebody marked as no longer a minor again, and says what comes back", async () => {
  const dialog = await recordAgain({ cleared_at: "2026-12-03T00:00:00Z", declared_under_age: true, age: null }, { "Date of birth": "2012-03-01" });
  expect(within(dialog).getByText("Sam Young was recorded before and is marked as no longer a minor. This is that record.")).toBeVisible();
  expect(within(dialog).getByText(/the consent on file counts again/)).toBeVisible();
  expect(within(dialog).getByText(/The record says: Declared under age · Guardian: Pat Young/)).toBeVisible();
  expect(within(dialog).queryByRole("button", { name: "Remove guardian" })).toBeNull();
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(bodies("/minors")).toHaveLength(2));
  expect(bodies("/minors")[1]).toEqual({ user_id: 40, record_version: "0.now", date_of_birth: "2012-03-01" });
});

// screens-07 r5 F4: a paper signed on version 1 was recorded on version 2.
it("names the text a desk signature is for and asks again when a newer one is published", async () => {
  await openEdit();
  const list = vi.mocked(staffRequest).getMockImplementation()!;
  let active = "v1";
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (String(path).endsWith("/guardian-terms")) return [{ id: 1, version: active, body: "Text", is_active: true, created_at: "2026-10-01T00:00:00Z", superseded_at: null }];
    if (String(path).endsWith("/consents") && JSON.parse(options!.body as string).terms_version !== active) throw new StructuredApiError(409, { code: "guardian_terms_changed" });
    return list(path, options);
  });
  fireEvent.click(screen.getByRole("button", { name: "Record desk signature", hidden: true }));
  const desk = await screen.findByRole("dialog", { name: "Desk signature for Sam Young" });
  expect(await within(desk).findByText(/The current text is version v1/)).toBeVisible();
  fireEvent.click(within(desk).getByRole("checkbox"));
  active = "v2";
  fireEvent.click(within(desk).getByRole("button", { name: "Record signature" }));
  expect(await within(desk).findByText(/The current text is version v2/)).toBeVisible();
  expect(within(desk).getByText(/The consent text has changed/)).toBeVisible();
  expect(within(desk).getByRole("checkbox")).not.toBeChecked();
  expect(within(desk).getByRole("button", { name: "Record signature" })).toBeDisabled();
});

// screens-07 r5 F5: an old list made a 12-year-old an adult after a colleague had corrected the age.
it("shows the corrected record before somebody is no longer treated as a minor", async () => {
  await openEdit({ record_version: "0.old", age: 17 });
  refuse({ record_version: "0.new", age: 12 }, "/minors/6/clear");
  fireEvent.click(screen.getByRole("button", { name: "No longer a minor", hidden: true }));
  const dialog = await screen.findByRole("dialog", { name: "No longer a minor" });
  fireEvent.click(within(dialog).getByRole("button", { name: "No longer a minor" }));
  expect(await within(dialog).findByText("Someone else changed this record, so nothing was saved.")).toBeVisible();
  expect(within(dialog).getByText(/The record now says: Age 12/)).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "No longer a minor" }));
  await waitFor(() => expect(bodies("/minors/6/clear")).toEqual([{ record_version: "0.old" }, { record_version: "0.new" }]));
});

// journeys-leads-r3 F6: an address that stands on several people is asked about, never guessed.
it("shows on the field which account numbers an address may mean", async () => {
  await openEdit();
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
  const list = vi.mocked(staffRequest).getMockImplementation()!;
  const question = "Several people here have this address. Enter the account number instead: 31, 42 (added at the desk).";
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (options?.method === "POST") throw new StructuredApiError(400, { user_email: [question] });
    return list(path, options);
  });
  fireEvent.click(screen.getByRole("button", { name: "Record a minor" }));
  const who = screen.getByLabelText("Their e-mail or account number");
  fireEvent.change(who, { target: { value: "family@example.org" } });
  fireEvent.change(screen.getByLabelText("Date of birth"), { target: { value: "2012-03-01" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText(question)).toBeVisible();
  expect(who).toHaveAttribute("aria-invalid", "true");
  expect(who).toHaveValue("family@example.org");
});

// screens-07 r7 F1: a consent signed while the dialog was open was ended by a save that never asked.
it("asks whose detail it is when somebody signed while the dialog was open", async () => {
  const dialog = await openEdit({ guardian_phone: "", consent_state: "none", current_consent_id: null, record_version: "old" });
  refuse({ guardian_phone: "", current_consent_signer: "Pat Young", record_version: "new" });
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "555 0199" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await within(dialog).findByText("Pat Young signed the consent on file.")).toBeVisible();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
  fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(bodies("/minors")).toHaveLength(2));
  expect(bodies("/minors")[1]).toEqual({ user_id: 40, record_version: "new", guardian_name: "Pat Young", guardian_phone: "555 0199", guardian_change: "correction" });
});

// screens-07 r7 F2: the signer's name over another one kept that person's e-mail and phone without a word.
it("asks when the signer's name replaces another name, and points at the contact that stays", async () => {
  const dialog = await openEdit({ guardian_name: "Lee Other", guardian_email: "lee@example.org", current_consent_signer: "Pat Young" });
  fireEvent.change(within(dialog).getByLabelText("Guardian's name"), { target: { value: "Pat Young" } });
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
  fireEvent.click(within(dialog).getByLabelText("Yes, this is the same person"));
  expect(within(dialog).getByText("Check the e-mail and phone too. They stay as recorded.")).toBeVisible();
  email(dialog, "pat@example.org");
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "555 0199" } });
  expect(within(dialog).queryByText(/They stay as recorded/)).toBeNull();
});

// screens-07 r8 F2: digits of another script counted as an empty number here and as a new one on the server.
it("asks about an added phone number typed in Arabic digits", async () => {
  const dialog = await openEdit({ guardian_phone: "", current_consent_signer: "Pat Young" });
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "٥٥٥ ٠١٩٩" } });
  expect(within(dialog).getByText("Is this the same guardian?")).toBeVisible();
  expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();
});

it("does not ask when the recorded number is written in other digits", async () => {
  const dialog = await openEdit({ current_consent_signer: "Pat Young" });
  fireEvent.change(within(dialog).getByLabelText("Guardian's phone"), { target: { value: "٥٥٥ ٠١٠٠" } });
  expect(within(dialog).queryByText("Is this the same guardian?")).toBeNull();
});
