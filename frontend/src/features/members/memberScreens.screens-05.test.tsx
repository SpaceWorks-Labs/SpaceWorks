// screens-05: small member-screen fixes that each belong to one component (F16, F20-F29).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import { StructuredApiError } from "../../lib/api/errors";
import { AccountDeletionBlockers } from "./AccountDeletionBlockers";
import { ReviewStep } from "./accountLink/AccountLinkReview";
import type { MergePreview } from "./accountLink/accountLinkApi";
import { MemberHistory } from "./MemberAccountLifecycle";
import { ProjectEditor } from "./memberProfile/ProjectEditor";
import { LinksField } from "./memberProfile/PublicContentFields";
import type { ProjectDraft } from "./memberProfile/types";
import { MemberRenewalPanel } from "./MemberRenewalPanel";
import { CardHolderSettings } from "./wallet/CardHolderSettings";
import type { MyCard } from "./wallet/api";
import { InviteAcceptPage } from "./wallet/InviteAcceptPage";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest, getAccessToken: () => "session" }));
vi.mock("./wallet/CardPhotoSection", () => ({ CardPhotoSection: () => null }));
beforeEach(() => { memberRequest.mockReset(); });
const show = (ui: React.ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);

it("F21: a link on a profile project can be removed", () => {
  const onChange = vi.fn();
  const project = { title: "Lamp", description: "", tags: [], links: [{ label: "Repo", url: "https://a.example" }, { label: "Old", url: "https://b.example" }] } as unknown as ProjectDraft;
  show(<ProjectEditor project={project} imageUrl={null} onChange={onChange} onRemove={vi.fn()} onImageChanged={vi.fn()} />);
  expect(screen.getAllByLabelText("Link URL")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Remove link 2" }));
  expect(onChange).toHaveBeenCalledWith({ ...project, links: [project.links[0]] });
});

it("an empty links list has no label that points at nothing", () => {
  const view = show(<LinksField links={[]} onChange={vi.fn()} />);
  for (const label of view.container.querySelectorAll("label[for]")) expect(document.getElementById(label.getAttribute("for")!)).not.toBeNull();
  expect(screen.getByRole("button", { name: "Add a link" })).toBeVisible();
});

it("F25, F26: deletion blockers name the space, in the reader's language", () => {
  const restore = activatePseudoLocale(["Manage bookings"]);
  try {
    show(<AccountDeletionBlockers slug="lab" blockers={[{ code: "upcoming_bookings", makerspace_id: 12, makerspace_slug: "lab", makerspace_name: "Kochi Lab",
      organization_id: null, count: 1, detail: "Cancel upcoming bookings." }]} />);
    expect(screen.getByRole("link", { name: pseudo("Manage bookings") })).toBeVisible();
    expect(screen.getByText("Kochi Lab")).toBeVisible();
    expect(document.body.textContent).not.toMatch(/12/);
  } finally { restore(); }
});

it("F26: account-link conflicts are kinds of record, not table names", () => {
  show(<ReviewStep preview={{ source: { id: 2, username: "old", display_name: "" }, privilege_diff: { roles_gained: [], duplicate_staff_rows: [] }, grace_opens: false,
    moves: { repoint: { rows: 0 }, keep_on_shell: { rows: 0 }, unique_resolve: { rows: 3, kept_on_shell: 3 } }, preview_sha256: "x", expires_at: "",
    conflicts: [{ model: "events.EventRegistration", field: "member", kept_on_shell: true }, { model: "events.EventCrewMember", field: "member", kept_on_shell: true },
      { model: "somewhere.NewTable", field: "owner_id", kept_on_shell: true }] } as unknown as MergePreview} />);
  expect(screen.getAllByText("Event records")).toHaveLength(1);
  expect(screen.getByText("Profile detail")).toBeVisible();
  expect(document.body.textContent).not.toMatch(/EventRegistration|NewTable|owner_id/);
});

it("F27: a new edit takes the old Saved away", async () => {
  memberRequest.mockResolvedValue({ public_check_on: false, verify_show_name: false, verify_show_photo: false, extras_opted_in: true, blood_group: "",
    emergency_contact_name: "", emergency_contact_phone: "1", email_format: "pdf" });
  show(<CardHolderSettings card={{ kind: "programme_card", id: 9, makerspace_id: 2, email_available: false } as unknown as MyCard} />);
  fireEvent.click(await screen.findByRole("button", { name: "Save" }));
  expect(await screen.findByText("Saved.")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Their phone"), { target: { value: "2" } });
  await waitFor(() => expect(screen.queryByText("Saved.")).toBeNull());
});

it("F28: a renewal photo over 8 MB is refused at once", async () => {
  memberRequest.mockResolvedValue({ term_id: 5, plan_name: "Monthly", ends_at: "2026-12-01T00:00:00Z", target_plan_name: "Monthly", waiting_for: null, asks_answers: false,
    asks_photo: true, application_schema: null, payment_mode: "online_or_hand", payment_instructions: "", renewal_payment_id: null });
  show(<MemberRenewalPanel makerspaceId={7} />);
  const input = await screen.findByLabelText("Current photo");
  const photo = new File(["x"], "me.jpg", { type: "image/jpeg" });
  Object.defineProperty(photo, "size", { value: 9 * 1024 * 1024 });
  fireEvent.change(input, { target: { files: [photo] } });
  expect(input).toHaveAccessibleDescription("This photo is larger than 8 MB. Choose a smaller one.");
});

it("F29: a broken invite link still leads somewhere", async () => {
  memberRequest.mockResolvedValue({ id: 1 });
  show(<InviteAcceptPage />);
  expect(await screen.findByRole("link", { name: "Open My cards" })).toHaveAttribute("href", "/member/cards");
});

it("F31: a failed history offers Retry", async () => {
  memberRequest.mockRejectedValue(new StructuredApiError(500, { detail: "Broken" }));
  show(<MemberHistory makerspaceId={7} />);
  expect(await screen.findByRole("button", { name: "Retry" })).toBeVisible();
});
