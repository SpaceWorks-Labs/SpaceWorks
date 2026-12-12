import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiError, placeFieldErrors } from "../../../lib/api/errors";
import { AnnouncementForm } from "./AnnouncementForm";
import { InstallTimeSignIn } from "../platformParity/InstallTimeSignIn";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

// UX-D (decision 1100): 400s placed on their fields through one helper; an unrecallable email is confirmed;
// the install-time sign-in choices are shown once the API returns them.
const mount = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);

beforeEach(() => { staffRequest.mockReset(); });

describe("placeFieldErrors", () => {
  it("puts shown fields on their field and everything else in one general message", () => {
    const error = apiError(400, { title: ["Too long."], audience: ["Unknown audience."], non_field_errors: ["Ends before it starts."] });
    const placed = placeFieldErrors(error, ["title"]);
    expect(placed.on("title")).toBe("Too long.");
    expect(placed.general).toBe("Unknown audience. Ends before it starts.");
  });

  it("uses the fallback, then the message, for anything that is not a validation 400", () => {
    expect(placeFieldErrors(apiError(503, { detail: "Down for maintenance." }), ["title"]).general).toBe("Down for maintenance.");
    expect(placeFieldErrors(apiError(403, { detail: "No." }), ["title"], "Confirm it's you.").general).toBe("Confirm it's you.");
    expect(placeFieldErrors(null, ["title"]).general).toBe("");
  });
});

describe("announcements", () => {
  function fill(email: boolean) {
    mount(<AnnouncementForm />);
    fireEvent.change(screen.getByRole("textbox", { name: "Title" }), { target: { value: "Maintenance" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "Down on Sunday." } });
    if (email) fireEvent.click(screen.getByRole("checkbox", { name: "Also email the staff of these spaces" }));
    fireEvent.click(screen.getByRole("button", { name: "Publish announcement" }));
  }

  it("asks before emailing staff and says the email cannot be recalled", async () => {
    staffRequest.mockResolvedValue({ id: 1 });
    fill(true);
    const dialog = await screen.findByRole("dialog", { name: "Publish and email the staff?" });
    expect(within(dialog).getByText(/An email cannot be recalled/)).toBeInTheDocument();
    expect(within(dialog).getByText(/staff of every space/)).toBeInTheDocument();
    expect(staffRequest).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Publish and send email" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/platform/announcements",
      expect.objectContaining({ method: "POST", body: expect.stringContaining('"send_email":true') }), "platform"));
  });

  it("publishes without a confirmation when no email is sent", async () => {
    staffRequest.mockResolvedValue({ id: 1 });
    fill(false);
    await waitFor(() => expect(staffRequest).toHaveBeenCalled());
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows a refused title on the Title field and keeps what was typed", async () => {
    staffRequest.mockRejectedValue(apiError(400, { title: ["Ensure this field has no more than 120 characters."] }));
    fill(false);
    const title = screen.getByRole("textbox", { name: "Title" });
    await waitFor(() => expect(title).toHaveAttribute("aria-invalid", "true"));
    expect(screen.getByText("Ensure this field has no more than 120 characters.")).toBeInTheDocument();
    expect(title).toHaveValue("Maintenance");
  });
});

describe("install-time sign-in choices (B1)", () => {
  const settings = (values: Record<string, unknown>) => ({ provider: "login_methods", values, secrets: [], info: {}, updated_at: null,
    last_changed: { at: null, by: null }, test: null });

  it("shows the real staff two-step and Clerk state once the API returns them", async () => {
    staffRequest.mockResolvedValue(settings({ password_enabled: true, mfa_enabled: false, clerk_enabled: true }));
    mount(<InstallTimeSignIn />);
    expect(await screen.findByText("Two-step sign-in for staff")).toBeInTheDocument();
    expect(screen.getByText(/Off for the whole deployment/)).toBeInTheDocument();
    expect(screen.getByText("Sign-in with Clerk")).toBeInTheDocument();
  });

  it("claims nothing while the API does not return them", async () => {
    staffRequest.mockResolvedValue(settings({ password_enabled: true }));
    mount(<InstallTimeSignIn />);
    await waitFor(() => expect(staffRequest).toHaveBeenCalled());
    expect(screen.queryByText("Two-step sign-in for staff")).toBeNull();
  });
});
