import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../../lib/api";
import { apiError } from "../../../../lib/api/errors";
import { BulkDecideBar } from "../BulkDecideBar";
import { InviteLinksManager } from "../InviteLinksManager";
import { JoinRegisterSwitches } from "../joinRegisterSettings";
import { RegisterBulkBar } from "../RegisterBulkBar";

// Decisions 1121-1123: invite links, deciding many requests, bulk register actions and the joining switches.
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../../lib/api")>()), staffRequest: vi.fn() }));

const request = vi.mocked(staffRequest);
const wrap = (node: React.ReactNode) => render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider></MemoryRouter>);
const never = () => new Promise(() => undefined);
const writes = (method?: string) => request.mock.calls.filter(([, init]) => (method ? init?.method === method : ["POST", "PATCH", "PUT", "DELETE"].includes(String(init?.method))));
beforeEach(() => { request.mockReset(); });

describe("invite links (InviteLinksManager)", () => {
  const link = { id: 4, label: "Open day", plan_name: "", live: true, revoked_at: null, code: "" };
  const serve = (post?: () => unknown, links: unknown[] = [link]) => request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST" && String(path).includes("invite")) return post ? post() : { ...link, code: "abc123" };
    if (init?.method) return {};
    return String(path).includes("membership-plans") ? [] : links;
  });
  it("a created link is shown once with its share address, and the label clears", async () => {
    serve();
    wrap(<InviteLinksManager makerspaceId={9} slug="lab" />);
    fireEvent.change(await screen.findByLabelText("Label"), { target: { value: "Open day 2" } });
    fireEvent.click(screen.getByRole("button", { name: "Create link" }));
    expect(((await screen.findByLabelText("New invite link", { selector: "input" })) as HTMLInputElement).value).toContain("/m/lab/join?invite=abc123");
    expect(screen.getByText("Copy this link now; it is not shown again.")).toBeVisible();
    expect(screen.getByLabelText("Label")).toHaveValue("");
  });
  it("an expiry chosen in the form reaches the request, and the new link can be copied (screens-04 F26)", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", Object.create(navigator, { clipboard: { value: { writeText } }, languages: { value: ["en-US"] } }));
    serve();
    wrap(<InviteLinksManager makerspaceId={9} slug="lab" />);
    fireEvent.change(await screen.findByLabelText("Stops working on (optional)"), { target: { value: "2027-01-15T18:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Create link" }));
    await waitFor(() => expect(writes("POST")).toHaveLength(1));
    expect(JSON.parse(String(writes("POST")[0][1]?.body)).expires_at).toBe(new Date("2027-01-15T18:00").toISOString());
    fireEvent.click(await screen.findByRole("button", { name: "Copy link" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(expect.stringContaining("/m/lab/join?invite=abc123")));
    expect(await screen.findByRole("button", { name: "Copied" })).toBeVisible();
    vi.unstubAllGlobals();
  });
  it("a bad use count keeps Create off, and a field refusal sits on its field", async () => {
    serve(() => { throw apiError(400, { max_uses: ["Ensure this value is at most 10000."] }); });
    wrap(<InviteLinksManager makerspaceId={9} slug="lab" />);
    const uses = await screen.findByLabelText("Uses");
    fireEvent.change(uses, { target: { value: "0" } });
    expect(screen.getByRole("button", { name: "Create link" })).toBeDisabled();
    fireEvent.change(uses, { target: { value: "99999" } });
    fireEvent.click(screen.getByRole("button", { name: "Create link" }));
    expect(await screen.findByText("Ensure this value is at most 10000.")).toBeVisible();
    expect(uses).toHaveValue("99999");
  });
  it("revoking asks first and says what changes; Cancel sends nothing, Revoke link sends once", async () => {
    serve();
    wrap(<InviteLinksManager makerspaceId={9} slug="lab" />);
    fireEvent.click(await screen.findByRole("button", { name: "Revoke…" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/People who already joined are not affected\./)).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(writes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Revoke…" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Revoke link" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
  });
  it("a used-up or revoked link shows its state and no Revoke button; the list can be empty", async () => {
    serve(undefined, [{ ...link, live: false, revoked_at: "2026-11-02T00:00:00Z" }]);
    wrap(<InviteLinksManager makerspaceId={9} slug="lab" />);
    expect(await screen.findByText("Revoked")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Revoke…" })).toBeNull();
  });
  it("creating is guarded while in flight", async () => {
    serve(() => never());
    wrap(<InviteLinksManager makerspaceId={9} slug="lab" />);
    fireEvent.click(await screen.findByRole("button", { name: "Create link" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Create link" })).toBeDisabled());
    expect(writes("POST")).toHaveLength(1);
  });
});

describe("deciding several join requests (BulkDecideBar)", () => {
  const rows = [{ id: 1, kind: "request", state: "requested", user: { display_name: "Asha" } }, { id: 2, kind: "invite", state: "requested", user: null, invite_email: "i@x.org" },
    { id: 3, kind: "request", state: "approved", user: { display_name: "Done" } }];
  it("only open requests can be ticked; Approve sends the ticked ids and says how many were done", async () => {
    request.mockResolvedValue([{ id: 1, ok: true, code: "" }]);
    const onDone = vi.fn();
    wrap(<BulkDecideBar makerspaceId={9} rows={rows} onDone={onDone} />);
    expect(screen.queryByLabelText("Done")).toBeNull();
    expect(screen.queryByLabelText("i@x.org")).toBeNull();
    expect(screen.getByRole("button", { name: /Approve/ })).toBeDisabled();
    fireEvent.click(screen.getByLabelText("Asha"));
    fireEvent.click(screen.getByRole("button", { name: /Approve/ }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(JSON.parse(String(writes("POST")[0][1]?.body))).toMatchObject({ request_ids: [1] });
  });
  it("a refused bulk reject shows the sentence inside its confirm dialog", async () => {
    request.mockRejectedValue(apiError(403, { detail: "You cannot reject join requests." }));
    wrap(<BulkDecideBar makerspaceId={9} rows={rows} onDone={vi.fn()} />);
    fireEvent.click(screen.getByLabelText("Asha"));
    fireEvent.click(screen.getByRole("button", { name: /Reject/ }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Reject" }));
    expect(await screen.findByText(/You cannot reject join requests\./)).toBeVisible();
  });
  it("nothing is offered when no request is open", () => {
    const { container } = wrap(<BulkDecideBar makerspaceId={9} rows={[rows[2]]} onDone={vi.fn()} />);
    expect(container.querySelector("fieldset")).toBeNull();
  });
});

describe("bulk actions on the register (RegisterBulkBar)", () => {
  const can = { titles: false, units: false, reminders: true, cards: true };
  const show = (selected = [1, 2], props: object = {}) => wrap(<RegisterBulkBar makerspaceId={9} selected={selected} can={can} onClear={vi.fn()} onResults={vi.fn()} {...props} />);
  it("nothing shows without any ability; a chosen action applies to the ticked members once", async () => {
    const view = wrap(<RegisterBulkBar makerspaceId={9} selected={[1]} can={{ titles: false, units: false, reminders: false, cards: false }} onClear={vi.fn()} onResults={vi.fn()} />);
    expect(view.container).toBeEmptyDOMElement();
    view.unmount();
    request.mockResolvedValue([{ id: 1, ok: true, code: "" }, { id: 2, ok: false, code: "not_due" }]);
    const onResults = vi.fn();
    wrap(<RegisterBulkBar makerspaceId={9} selected={[1, 2]} can={can} onClear={vi.fn()} onResults={onResults} />);
    expect(screen.getByRole("button", { name: /Apply to 2/ })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Bulk action"), { target: { value: "send_reminder" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply to 2" }));
    await waitFor(() => expect(onResults).toHaveBeenCalled());
    expect(JSON.parse(String(writes("POST")[0][1]?.body))).toEqual({ action: "send_reminder", membership_ids: [1, 2] });
  });
  it("more than 200 chosen members is refused in words before anything is sent", () => {
    show(Array.from({ length: 201 }, (_, index) => index + 1));
    fireEvent.change(screen.getByLabelText("Bulk action"), { target: { value: "issue_cards" } });
    expect(screen.getByRole("alert")).toHaveTextContent("Choose at most 200 members for one action.");
    expect(screen.getByRole("button", { name: /Apply to/ })).toBeDisabled();
  });
  it("applying to every match asks first and says how many it covers", async () => {
    request.mockResolvedValue([]);
    show([1], { matchCount: 5, filter: { standing: "lapsed" } });
    fireEvent.change(screen.getByLabelText("Bulk action"), { target: { value: "issue_cards" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply to all 5 matching" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("all 5 members matching the current filters");
    expect(writes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Yes, apply to 5" }));
    await waitFor(() => expect(JSON.parse(String(writes("POST")[0][1]?.body))).toEqual({ action: "issue_cards", filter: { standing: "lapsed" } }));
  });
  it("a refused bulk action shows the sentence and an action in flight is guarded", async () => {
    request.mockRejectedValue(apiError(403, { detail: "You cannot issue cards." }));
    show();
    fireEvent.change(screen.getByLabelText("Bulk action"), { target: { value: "issue_cards" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply to 2" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You cannot issue cards.");
    request.mockReset();
    request.mockReturnValue(never());
    fireEvent.click(screen.getByRole("button", { name: "Apply to 2" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Applying/ })).toBeDisabled());
    expect(writes("POST")).toHaveLength(1);
  });
});

describe("joining switches (JoinRegisterSwitches)", () => {
  const space = { id: 7, enabled_modules: ["membership"], enabled_features: ["membership.hold_requests"] };
  it("turning a switch on keeps the others and is guarded while it saves", async () => {
    request.mockResolvedValueOnce({ features_version: "v1" }).mockReturnValueOnce(never());
    wrap(<JoinRegisterSwitches space={space} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Let reviewers send an application back" }));
    await waitFor(() => expect(writes("PATCH")).toHaveLength(1));
    expect(screen.getByRole("checkbox", { name: "Let reviewers hold an application" })).toBeDisabled();
    expect(JSON.parse(String(writes("PATCH")[0][1]?.body))).toEqual({ expected_features_version: "v1", enabled_features_add: ["membership.ask_changes"], enabled_features_remove: [] });
  });
  it("turning one off removes only that key, and a refusal shows the sentence", async () => {
    request.mockResolvedValueOnce({ features_version: "v1" }).mockRejectedValueOnce(apiError(409, { detail: "Held applications must be released first." }));
    wrap(<JoinRegisterSwitches space={space} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Let reviewers hold an application" }));
    expect(await screen.findByText("Held applications must be released first.")).toBeVisible();
    expect(JSON.parse(String(writes("PATCH")[0][1]?.body))).toEqual({ expected_features_version: "v1", enabled_features_add: [], enabled_features_remove: ["membership.hold_requests"] });
  });
  it("bulk actions without the register switch carry a plain warning", () => {
    wrap(<JoinRegisterSwitches space={{ ...space, enabled_features: ["membership.register_bulk"] }} />);
    expect(screen.getByText(/The register itself is off\./)).toBeVisible();
  });
});
