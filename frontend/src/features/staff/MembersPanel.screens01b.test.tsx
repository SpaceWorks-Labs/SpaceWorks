import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { MembersPanel } from "./MembersPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...(await vi.importActual<typeof import("../../lib/api")>("../../lib/api")), staffRequest }));

const member = (id: number, name: string) => ({ id, status: "active", user: { id: id + 100, username: name.toLowerCase(), email: "", display_name: name },
  assigned_role: { id: 1, name: "Member", slug: "member" }, role_ids: [1], roles: [{ id: 1, name: "Member", slug: "member" }],
  can_refer: false, can_verify: false, verified_at: null, activated_at: null, revoked_at: null, revocation_reason: "",
  waiver_accepted_at: null, waiver_version_accepted: null, waiver_current: true, waiver_required: true, payment: null });
const page = (results: unknown[], count = results.length) => ({ count, next: null, previous: null, results });
const pending = () => new Promise(() => {});

let roster: (url: URL) => unknown;
let requests: (url: URL) => unknown;
beforeEach(() => {
  roster = () => page([member(7, "Asha"), member(8, "Bela")]);
  requests = () => page([]);
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    const url = new URL(path, "http://x");
    if (path === "/admin/memberships/7/verify" && init) return Promise.reject(new StructuredApiError(409, { detail: "Asha has no confirmed email." }));
    if (url.pathname === "/admin/memberships") return Promise.resolve(roster(url));
    if (url.pathname === "/admin/membership-requests") return Promise.resolve(requests(url));
    if (path.endsWith("/roles")) return Promise.resolve([{ id: 1, name: "Member", slug: "member", granted_actions: [] }]);
    return Promise.resolve([]);
  });
});
const show = (url = "/admin/members") => render(<MemoryRouter initialEntries={[url]}>
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MembersPanel makerspaceId={3} membershipEnabled actorActions={["manage_makerspace"]} isSuperadmin onAuthRefresh={() => {}} />
  </QueryClientProvider></MemoryRouter>);

it("keeps the search field and its focus while the next result loads (F8)", async () => {
  show();
  await screen.findByText("Asha");
  roster = pending;
  const search = screen.getByRole("searchbox", { name: "Search by name or email" });
  search.focus();
  fireEvent.change(search, { target: { value: "as" } });
  await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("q=as"))).toBe(true));
  expect(screen.getByRole("searchbox", { name: "Search by name or email" })).toBe(search);
  expect(search).toHaveFocus();
});

it("keeps the search field when a search matches nobody (F8)", async () => {
  show();
  await screen.findByText("Asha");
  roster = url => url.searchParams.get("q") ? page([]) : page([member(7, "Asha")]);
  fireEvent.change(screen.getByRole("searchbox", { name: "Search by name or email" }), { target: { value: "zz" } });
  await waitFor(() => expect(screen.queryByText("Asha")).toBeNull());
  expect(screen.getByRole("searchbox", { name: "Search by name or email" })).toHaveValue("zz");
});

it("goes back a page when the last member of a page is gone", async () => {
  roster = url => { if (url.searchParams.get("page") === "2") throw new StructuredApiError(404, { code: "not_found", detail: "Invalid page." }); return page([member(7, "Asha")]); };
  staffRequest.mockImplementation((path: string) => {
    const url = new URL(path, "http://x");
    if (url.pathname === "/admin/memberships") { try { return Promise.resolve(roster(url)); } catch (error) { return Promise.reject(error); } }
    return Promise.resolve(path.endsWith("/roles") ? [] : page([]));
  });
  show("/admin/members?page=2");
  expect(await screen.findByText("Asha")).toBeInTheDocument();
});

it("shows a refused change only on the member it was about, and not again later (F17)", async () => {
  show();
  fireEvent.click(await screen.findByText("Asha"));
  let drawer = screen.getByRole("dialog", { name: "Asha" });
  fireEvent.keyDown(drawer, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "Actions for Asha" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Verify" }));
  // The list says it above the rows, where the press was made (F21).
  expect(await screen.findByRole("alert")).toHaveTextContent("Asha has no confirmed email.");

  fireEvent.click(screen.getByText("Bela"));
  drawer = screen.getByRole("dialog", { name: "Bela" });
  expect(within(drawer).queryByRole("alert")).toBeNull();
  fireEvent.keyDown(drawer, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.queryByRole("alert")).toBeNull();
});

it("does not present a filtered number as the number of members (F35)", async () => {
  roster = url => url.searchParams.get("q") ? page([member(7, "Asha")], 1) : page([member(7, "Asha"), member(8, "Bela")], 240);
  show();
  await screen.findByText("Bela");
  expect(screen.getByRole("tab", { name: /^Members/ })).toHaveTextContent("240");
  fireEvent.change(screen.getByRole("searchbox", { name: "Search by name or email" }), { target: { value: "asha" } });
  await waitFor(() => expect(screen.queryByText("Bela")).toBeNull());
  expect(screen.getByRole("tab", { name: /^Members/ })).toHaveTextContent(/^Members$/);
});

it("asks before stating that a member signed in person, naming them (F14)", async () => {
  roster = () => page([{ ...member(7, "Asha"), waiver_current: false }]);
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Record witnessed acceptance" }));
  expect(staffRequest.mock.calls.some(([path]) => String(path).endsWith("/waiver/witness"))).toBe(false);
  const dialog = screen.getByRole("dialog", { name: "Record that Asha accepted the waiver?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "I saw them accept" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/memberships/7/waiver/witness", { method: "POST", body: "{}" }));
});
