import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { VolunteerLog } from "../features/community/member/VolunteerLog";
import { MemberQuizzes } from "../features/forms/MemberQuizzes";
import { newQuizSchema } from "../features/forms/quizApi";
import { MemberDetailsTask } from "../features/members/MemberDetailsTask";
import { MemberWaitlist } from "../features/members/MemberWaitlist";
import { PublicPrintRequestPage } from "../features/printing/PublicPrintRequestPage";
import { BookingReservationEditor } from "../features/staff/BookingReservationEditor";
import { EventsPanel } from "../features/staff/EventsPanel";
import { ProblemReportCard } from "../features/staff/panels/ProblemReportCard";
import { MovedSpacesSection } from "../features/staff/platformConsole/MovedSpacesSection";
import { NativeAppForm } from "../features/staff/platformParity/NativeAppForm";
import { ShopCashUp } from "../features/staff/shop/ShopCashUp";
import { TenantMigrationImports } from "../features/staff/TenantMigrationImports";
import { AppleCredentialForm, GoogleCredentialForm } from "../features/walletCredentials/WalletCredentialForms";
import { hasUnsavedWork } from "../lib/unsavedWork";
import { mountForm, provesUnsaved, type UnsavedCase } from "./unsavedCases";

// leave-guard-r3 F3, fifth group: long texts, and the page that makes a new event.
const { request, print } = vi.hoisted(() => ({ request: vi.fn(), print: { fetchPrintQueues: vi.fn(), fetchPublicConsumablePools: vi.fn(), fetchPrintStatus: vi.fn(),
  presignPrintUpload: vi.fn(), submitPrintRequest: vi.fn(), uploadToStorage: vi.fn() } }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request, memberRequest: request,
  tenantPublicRequest: (_slug: string, path: string, init?: RequestInit) => request(path, init) }));
vi.mock("../features/printing/publicApi", () => print);
vi.mock("../features/payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("../features/staff/EventCollaborationReview", () => ({ useEventCollaborationReview: () => ({}) }));
vi.mock("../features/staff/EventPartnersSection", async original => ({ ...await original<object>(), EventPartnersSection: () => null }));
vi.mock("../lib/tenant", async original => {
  const bootstrap = { makerspace: { slug: "lab", name: "Lab" }, modules: ["machine_service"], branding: { display_name: "Lab" }, features: [] };
  return { ...await original<object>(), useTenant: () => ({ mode: "single", slug: "lab", modules: new Set(["machine_service"]), bootstrap }), useTenantPath: () => (part = "") => `/${part}` };
});
vi.mock("../features/inventory/machineIntakeAvailability", () => ({ machineIntakeAvailable: () => true }));

const none = vi.fn();
const question = [{ id: "why", label: "Why join?", type: "short_text", options: [], required: true }];
const quiz = { id: 3, title: "Shop safety", description: "", revision: 1, attempts_left: null };
const offer = { id: 2, product: 5, product_name: "Saw", quantity: 2, status: "offered", position: null, offered_at: "2026-11-02T10:00:00Z", offer_expires_at: "2026-11-03T10:00:00Z", created_at: "2026-11-01T10:00:00Z" };
const move = { id: 7, makerspace: { id: 107, name: "Forge", slug: "forge", archived_at: "2026-12-01T00:00:00Z" }, pairing_id: "p7", migration_id: "m7", archive_digest: "a", target_deployment_id: "t",
  target_fingerprint: "f", state: "migrated_out", migrated_out_at: "2026-12-01T00:00:00Z", reopened_at: null, receipt_id: "r7", can_recover: true };
const report = { id: 3, requester_username: "Ada", label: "Drill", note: "", created_at: "2026-11-01T10:00:00Z", items: [] };
const space = { id: 8, makerspace_id: 3, name: "Workshop", kind: "bench", capacity: 1, custom_form: [], cancellation_cutoff_hours: 2 } as never;
const booking = { id: 4, space_id: 8, name: "Maker", starts_at: "2099-10-16T10:00:00Z", ends_at: "2099-10-16T11:00:00Z", status: "confirmed", note: "Note", custom_answers: null } as never;
beforeEach(() => {
  print.fetchPrintQueues.mockResolvedValue([{ id: 1, machine_type_id: 2 }]);
  print.fetchPublicConsumablePools.mockResolvedValue([]);
  request.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method) return init.method === "PUT" ? { complete: true, answers: {} } : {};
    if (path.endsWith("/waitlist")) return [offer];
    if (path.endsWith("/attempts")) return { attempts_left: null, results: [] };
    if (path.endsWith("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
    if (/quizzes\/3/.test(path)) return { ...quiz, schema: { ...newQuizSchema(), questions: [{ id: "why", type: "short_text", label: "Why the goggles?", required: false }] } };
    if (path.includes("/moves")) return { count: 1, next: null, previous: null, results: [move] };
    if (/imports|makerspaces$|volunteer|credit/.test(path)) return [];
    return { count: 0, next: null, previous: null, results: [] };
  });
});

const cases: UnsavedCase[] = [
  ["a test's answers", <MemberQuizzes makerspaceId={7} />, /^Why the goggles/, { open: ["Open Shop safety"] }],
  ["a waitlist claim", <MemberWaitlist makerspaceId={7} makerspaceSlug="lab" />, "What do you need it for?", { open: ["Request it"] }],
  ["a member's details", <MemberDetailsTask makerspaceId={7} status={{ complete: false, blocking: false, missing: question, application_schema: question, answers: {} } as never} />, /^Why join/],
  ["volunteer hours", <VolunteerLog makerspaceId={7} />, /^What you did/],
  ["a reservation's note", <BookingReservationEditor space={space} booking={booking} />, "Reservation note", { open: ["Edit note and answers"] }],
  ["a reservation's new time", <BookingReservationEditor space={space} booking={booking} />, /^New start/, { open: ["Edit booking time"], typed: "2099-10-17T10:00" }],
  ["a triage note", <ProblemReportCard row={report} makerspace={{ id: 7 } as never} onTriaged={none} />, "Triage note"],
  ["an abort receipt", <MovedSpacesSection />, /Stop the import for good/],
  ["a native app", <NativeAppForm />, /^Signer digests/],
  ["a cash count", <ShopCashUp makerspaceId={4} canManage onLeave={none} />, "Opening float", { typed: "50" }],
  ["Apple's credentials", <AppleCredentialForm pending={false} onSubmit={none} />, /^Pass Type ID/],
  ["Google's credentials", <GoogleCredentialForm pending={false} onSubmit={none} />, "Issuer ID"],
  ["an import's digest", <TenantMigrationImports pairings={[]} />, "Source archive digest"],
  ["a print request", <PublicPrintRequestPage />, /brief/i],
  ["a new event", <EventsPanel makerspaceId={3} />, "Title", { open: ["New event"] }],
  ["a new series", <EventsPanel makerspaceId={3} />, "Series title", { open: ["New series"] }],
];
it.each(cases)("%s: untouched holds nothing, typed text does, put back it does not", async (...one) => { await provesUnsaved(one); });

it("a triage that was saved is no unsaved work", async () => {
  mountForm(<ProblemReportCard row={report} makerspace={{ id: 7 } as never} onTriaged={none} />);
  fireEvent.change(screen.getByLabelText("Triage note"), { target: { value: "Nothing wrong" } });
  fireEvent.click(screen.getByRole("radio", { name: "No issue" }));
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save triage" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});
