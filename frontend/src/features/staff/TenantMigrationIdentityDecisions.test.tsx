/** import-without-address: a person whose address an account here already uses can be added without it, on the screen. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { StrictMode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { LiveAnnouncer } from "../../components/ui/EmptyState";
import { StructuredApiError } from "../../lib/api/errors";
import { listenToAnnouncer } from "../../test/announcer";
import { TenantMigrationIdentityDecisions } from "./TenantMigrationIdentityDecisions";
import type { ImportJob } from "./tenantMigrationApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const person = (id: number, name: string) => ({ id, username: name.toLowerCase(), email: `${name.toLowerCase()}@example.test`, first_name: name,
  last_name: "", display_name: name, phone: "", date_joined: "2026-01-01T00:00:00Z" });
const job = { id: "job-1", status: "awaiting_identity" } as ImportJob;
const refused = new StructuredApiError(400, { detail: "An account here already uses the address of 1 person(s) below.", code: "address_held_here", address_held: ["12"] });
const sent = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST").map(([, init]) => JSON.parse(String(init.body)).decisions);

beforeEach(() => {
  staffRequest.mockReset();
  let posts = 0;
  staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method !== "POST") return [person(12, "Ada"), person(13, "Bo")];
    posts += 1;
    if (posts === 1) throw refused;
    return { ...job, status: "ready" };
  });
});

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = (current: ImportJob) => <StrictMode><LiveAnnouncer><QueryClientProvider client={client}>
    <TenantMigrationIdentityDecisions job={current} /></QueryClientProvider></LiveAnnouncer></StrictMode>;
  const { rerender } = render(tree(job));
  // The import panel passes the job the server answered with (setQueryData), which is now ready.
  return { ready: () => rerender(tree({ ...job, status: "ready" } as ImportJob)) };
}

it("offers the walk-in without address only to the refused person, says what it means, and is accepted", async () => {
  const { ready } = mount();
  // The button waits for the list of people.
  await screen.findByText("Ada");
  fireEvent.click(screen.getByRole("button", { name: "Submit all identity decisions" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("already uses the address");
  const choice = screen.getByRole("checkbox", { name: "Add as a walk-in without address or sign-in" });
  expect(choice).toHaveAccessibleDescription("They arrive as a walk-in without sign-in or staff role.");
  expect(screen.getAllByRole("checkbox")).toHaveLength(1);
  expect(within(screen.getByText("Ada").closest("article")!).getByRole("checkbox")).toBe(choice);
  fireEvent.click(choice);
  expect(choice).toBeChecked();
  const log = listenToAnnouncer();
  fireEvent.click(screen.getByRole("button", { name: "Submit all identity decisions" }));
  await waitFor(() => expect(sent()).toHaveLength(2));
  expect(sent()[1]).toEqual([
    expect.objectContaining({ source_user_id: "12", identity_resolution: "create_walk_in", without_address: true }),
    expect.not.objectContaining({ without_address: true }),
  ]);
  ready();
  await waitFor(() => expect(log.said).toEqual(["Identity decisions accepted. Review the choices above before running the import."]));
});

it("drops the choice when the person is linked to the account here instead", async () => {
  mount();
  // The button waits for the list of people.
  await screen.findByText("Ada");
  fireEvent.click(screen.getByRole("button", { name: "Submit all identity decisions" }));
  fireEvent.click(await screen.findByRole("checkbox", { name: "Add as a walk-in without address or sign-in" }));
  fireEvent.change(screen.getByLabelText("Identity resolution for Ada"), { target: { value: "link_existing" } });
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.getByText("An account here already uses this person's address. Link that account, or add them without it.")).toBeVisible();
});

// backend-B07-r7 F2: a link to an account with another address is confirmed for that person alone.
it("asks to confirm a linked account with another address for that person only, unticked, and sends other_address", async () => {
  const differs = new StructuredApiError(400, { detail: "The account chosen for 1 person(s) below has another address.", code: "address_differs", address_differs: ["12"] });
  let posts = 0;
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.includes("/platform/accounts?")) return [{ id: 42, username: "ada.here", account_kind: "human", is_active: true, access_status: "active", mfa_enabled: true, staff_role_count: 0 }];
    if (init?.method !== "POST") return [person(12, "Ada"), person(13, "Bo")];
    posts += 1;
    if (posts === 1) throw differs;
    return { ...job, status: "ready" };
  });
  mount();
  fireEvent.change(await screen.findByLabelText("Identity resolution for Ada"), { target: { value: "link_existing" } });
  fireEvent.change(screen.getByLabelText("User name of the account here for Ada"), { target: { value: "ada.here" } });
  fireEvent.click(screen.getByRole("button", { name: "Find account" }));
  fireEvent.click(await screen.findByRole("button", { name: "Link to ada.here (account 42)" }));
  fireEvent.click(screen.getByRole("button", { name: "Submit all identity decisions" }));
  const confirm = await screen.findByRole("checkbox", { name: "Account 42 is Ada" });
  expect(confirm).not.toBeChecked();
  expect(confirm).toHaveAccessibleDescription("Whoever signs in to that account gets Ada's history, memberships and payments from the old server.");
  expect(screen.getAllByRole("checkbox")).toHaveLength(1);
  // No address is shown: the refusal names numbers only.
  expect(screen.getByText(/has another address than on the old server/)).not.toHaveTextContent("@");
  fireEvent.click(confirm);
  fireEvent.click(screen.getByRole("button", { name: "Submit all identity decisions" }));
  await waitFor(() => expect(sent()).toHaveLength(2));
  expect(sent()[1]).toEqual([
    expect.objectContaining({ source_user_id: "12", identity_resolution: "link_existing", target_user_id: 42, other_address: true }),
    expect.not.objectContaining({ other_address: true }),
  ]);
});

it("clears the confirmation when another account is chosen", async () => {
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.includes("/platform/accounts?")) return [{ id: 42, username: "ada.here", account_kind: "human", is_active: true, access_status: "active", mfa_enabled: true, staff_role_count: 0 }];
    if (init?.method !== "POST") return [person(12, "Ada"), person(13, "Bo")];
    throw new StructuredApiError(400, { detail: "Check each one.", code: "address_differs", address_differs: ["12"] });
  });
  mount();
  fireEvent.change(await screen.findByLabelText("Identity resolution for Ada"), { target: { value: "link_existing" } });
  fireEvent.change(screen.getByLabelText("User name of the account here for Ada"), { target: { value: "ada.here" } });
  fireEvent.click(screen.getByRole("button", { name: "Find account" }));
  fireEvent.click(await screen.findByRole("button", { name: "Link to ada.here (account 42)" }));
  fireEvent.click(screen.getByRole("button", { name: "Submit all identity decisions" }));
  fireEvent.click(await screen.findByRole("checkbox", { name: "Account 42 is Ada" }));
  fireEvent.change(screen.getByLabelText("User name of the account here for Ada"), { target: { value: "someone.else" } });
  expect(screen.queryByRole("checkbox")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Find account" }));
  fireEvent.click(await screen.findByRole("button", { name: "Link to ada.here (account 42)" }));
  expect(screen.getByRole("checkbox", { name: "Account 42 is Ada" })).not.toBeChecked();
});

// backend-B07-r8 F2: a closed or erased account is named in plain words, at that person, until another is chosen.
it("says in plain words that the chosen account is closed, and drops it once another account is chosen", async () => {
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.includes("/platform/accounts?")) return [{ id: 42, username: "ada.here", account_kind: "human", is_active: true, access_status: "active", mfa_enabled: true, staff_role_count: 0 }];
    if (init?.method !== "POST") return [person(12, "Ada"), person(13, "Bo")];
    throw new StructuredApiError(400, { detail: "The account chosen for 1 person(s) below is closed, erased or cannot hold their staff roles.", code: "account_unlinkable", account_unlinkable: ["12"] });
  });
  mount();
  fireEvent.change(await screen.findByLabelText("Identity resolution for Ada"), { target: { value: "link_existing" } });
  fireEvent.change(screen.getByLabelText("User name of the account here for Ada"), { target: { value: "ada.here" } });
  fireEvent.click(screen.getByRole("button", { name: "Find account" }));
  fireEvent.click(await screen.findByRole("button", { name: "Link to ada.here (account 42)" }));
  fireEvent.click(screen.getByRole("button", { name: "Submit all identity decisions" }));
  const note = "Account 42 here is closed, erased or cannot hold this person's staff roles, so they cannot be linked to it. Choose another account, or create a walk-in.";
  expect(await screen.findByText(note)).toBeVisible();
  expect(within(screen.getByText("Ada").closest("article")!).getByText(note)).toBeVisible();
  expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("User name of the account here for Ada"), { target: { value: "someone.else" } });
  expect(screen.queryByText(note)).toBeNull();
});
