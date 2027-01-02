import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import { StaffListContext } from "./StaffListContext";
import { WalkInMemberForm } from "./WalkInMemberForm";
import type { PublicAdmission } from "../members/membershipAdmissionApi";
import { expectNoA11yViolations } from "../../test/axe";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));
const settings: PublicAdmission = { join_mode: "open", vouches_required: 1, application_schema: null, payment_timing: "after_activation", default_plan: null, joining_fee: "0.00" };
function show() {
  const created = vi.fn();
  const view = render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><WalkInMemberForm makerspaceId={7} onCreated={created} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Not a member yet? Add a walk-in" }));
  return { created, ...view };
}
beforeEach(() => { vi.mocked(staffRequest).mockReset(); });
describe("walk-in admission gates", () => {
  it("shows a refused submit under each field and focuses the summary that links to them (UX-PRO S1)", async () => {
    vi.mocked(staffRequest).mockImplementation((_path, options) => (options?.method === "POST"
      ? Promise.reject(new StructuredApiError(400, { email: ["Enter a valid email address."], phone: ["Enter a valid phone number."] }))
      : Promise.resolve(settings)) as ReturnType<typeof staffRequest>);
    show();
    expect(screen.getByLabelText("Phone (optional)")).toHaveAttribute("type", "tel");
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Jo" } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Add walk-in" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Add walk-in" }));
    const summary = (await screen.findByText("Check the highlighted fields")).parentElement!;
    await waitFor(() => expect(summary).toHaveFocus());
    expect(screen.getByLabelText("Email (optional)")).toHaveAccessibleDescription(expect.stringContaining("Enter a valid email address."));
    expect(screen.getByLabelText("Phone (optional)")).toHaveAttribute("aria-invalid", "true");
    fireEvent.click(screen.getByRole("link", { name: "Phone: Enter a valid phone number." }));
    expect(screen.getByLabelText("Phone (optional)")).toHaveFocus();
    expect(screen.queryByRole("alert")).toBeNull();
  });
  it("selects an active walk-in only after the borrower list refreshes", async () => {
    vi.mocked(staffRequest).mockImplementation((_path, options) => Promise.resolve(options?.method === "POST" ? { user_id: 8, display_name: "Jo", username: "walkin_jo" } : settings) as ReturnType<typeof staffRequest>);
    const { created } = show();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Jo" } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Add walk-in" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Add walk-in" }));
    await waitFor(() => expect(created).toHaveBeenCalledWith(8));
  });
  // persona-fx-borrowers F5 (decision 2135): a returning walk-in is offered, not recorded a second time.
  it("offers the walk-in who has this phone number, or a new record for someone else", async () => {
    vi.mocked(staffRequest).mockImplementation((_path, options) => {
      if (options?.method !== "POST") return Promise.resolve(settings) as ReturnType<typeof staffRequest>;
      const body = JSON.parse(String(options.body));
      return (body.existing_user_id || body.another_person ? Promise.resolve({ user_id: body.existing_user_id ?? 9, display_name: "Ada", username: "walkin_ada" })
        : Promise.reject(new StructuredApiError(409, { code: "possible_duplicate", detail: "Known.", candidates: [{ user_id: 5, display_name: "Ada" }] }))) as ReturnType<typeof staffRequest>;
    });
    const add = async () => {
      fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Ada L" } });
      fireEvent.change(screen.getByLabelText(/^Phone/), { target: { value: "0151 234567" } });
      await waitFor(() => expect(screen.getByRole("button", { name: "Add walk-in" })).toBeEnabled());
      fireEvent.click(screen.getByRole("button", { name: "Add walk-in" }));
    };
    const { created, container } = show();
    await add();
    const pick = await screen.findByRole("button", { name: "Use Ada" });
    expect(screen.queryByText("Known.")).toBeNull();
    await expectNoA11yViolations(container);
    fireEvent.click(pick);
    await waitFor(() => expect(created).toHaveBeenCalledWith(5));
    fireEvent.click(await screen.findByRole("button", { name: "Not a member yet? Add a walk-in" }));
    await add();
    fireEvent.click(await screen.findByRole("button", { name: "No, add a new person" }));
    await waitFor(() => expect(created).toHaveBeenCalledWith(9));
  });
  // persona-fx-borrowers F8 and F1.
  it("tells the desk what to say about privacy and links the space's notice", () => {
    vi.mocked(staffRequest).mockResolvedValue(settings as never);
    render(<QueryClientProvider client={new QueryClient()}><StaffListContext.Provider value={{ ownerName: "desk", canShare: false, makerspace: { id: 7, slug: "lab" } }}>
      <WalkInMemberForm makerspaceId={7} onCreated={vi.fn()} /></StaffListContext.Provider></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Not a member yet? Add a walk-in" }));
    expect(screen.getByText(/they can ask for deletion at the desk/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Privacy policy" })).toHaveAttribute("href", "/m/lab/privacy");
    expect(screen.getByText(/link to switch on loan reminders/)).toBeVisible();
  });
  it("keeps an awaiting-payment applicant out of the handout selection", async () => {
    vi.mocked(staffRequest).mockImplementation((_path, options) => Promise.resolve(options?.method === "POST" ? { user_id: 8, display_name: "Jo", username: "walkin_jo", admission_request: { id: 21, state: "awaiting_payment", admission_payment: { id: 9, amount: "25.00", currency: "usd", status: "pending" } } } : { ...settings, payment_timing: "before_activation" }) as ReturnType<typeof staffRequest>);
    const { created } = show();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Jo" } });
    await waitFor(() => expect(screen.getByRole("button", { name: "Add walk-in" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Add walk-in" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Walk-in application #21 · Awaiting payment");
    expect(screen.getByText(/record payment with a receipt/)).toBeVisible();
    expect(screen.getByText("Admission charge: $25.00")).toBeVisible();
    expect(created).not.toHaveBeenCalled();
  });
  it("validates and sends staff-collected application answers for a vouch applicant", async () => {
    const schema = [{ id: "why", label: "Why join?", type: "paragraph", options: [], required: true }];
    vi.mocked(staffRequest).mockImplementation((_path, options) => Promise.resolve(options?.method === "POST" ? { user_id: 8, display_name: "Jo", username: "walkin_jo", admission_request: { id: 21, state: "awaiting_vouches" } } : { ...settings, join_mode: "vouch", application_schema: schema }) as ReturnType<typeof staffRequest>);
    const { created, container } = show();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Jo" } });
    await screen.findByLabelText(/Why join/);
    fireEvent.click(screen.getByRole("button", { name: "Add walk-in" }));
    expect(screen.getByText("This question is required.")).toBeVisible();
    expect(vi.mocked(staffRequest).mock.calls.some(([, options]) => options?.method === "POST")).toBe(false);
    fireEvent.change(screen.getByLabelText(/Why join/), { target: { value: "Learn woodworking" } });
    await expectNoA11yViolations(container);
    fireEvent.click(screen.getByRole("button", { name: "Add walk-in" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Awaiting vouches");
    const post = vi.mocked(staffRequest).mock.calls.find(([, options]) => options?.method === "POST")!;
    expect(JSON.parse(String(post[1]?.body))).toMatchObject({ application_answers: { why: "Learn woodworking" } });
    expect(created).not.toHaveBeenCalled();
  });
  it("refuses creation in closed mode", async () => {
    vi.mocked(staffRequest).mockResolvedValue({ ...settings, join_mode: "closed" });
    show(); fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Jo" } });
    expect(await screen.findByText("Membership applications are closed.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Add walk-in" })).toBeDisabled();
  });
  it("keeps creation disabled when admission conditions could not be loaded", async () => {
    vi.mocked(staffRequest).mockRejectedValue(new Error("Unable to load admission conditions."));
    show(); fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Jo" } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Unable to load admission conditions.");
    expect(screen.getByRole("button", { name: "Add walk-in" })).toBeDisabled();
  });
});
