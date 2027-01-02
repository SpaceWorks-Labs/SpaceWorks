import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, renderHook, screen } from "@testing-library/react";
import type { ReactElement, ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { MakerspaceEmailSettings } from "./MakerspaceEmailSettings";
import { useMakerspaceSettingsSections } from "./makerspaceSettingsSections";
import type { Makerspace } from "./StaffPanels";
import { WholeSpaceFieldset } from "./units/unitLimit";

const { query, emailEditor, units } = vi.hoisted(() => ({ query: vi.fn(), emailEditor: vi.fn(), units: vi.fn() }));
vi.mock("./units/unitsApi", () => ({ useMemberUnits: units }));
vi.mock("./StaffPanels", () => ({ useStaffGet: query }));
vi.mock("../deployment/useEmailSettings", () => ({ useEmailSettings: emailEditor }));
vi.mock("../deployment/EmailTransportFields", () => ({ EmailTransportFields: () => <p>Transport fields</p> }));
vi.mock("./SpaceEmailSender", () => ({ SpaceEmailSender: ({ makerspaceId }: { makerspaceId: number }) => <p>Sender for {makerspaceId}</p> }));
vi.mock("../hosting/hostingApi", () => ({ useHostingAvailability: () => false }));

const space = (modules: string[]) => ({ id: 7, name: "Community lab", slug: "lab", enabled_modules: modules, enabled_features: [] }) as unknown as Makerspace;
const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
const sections = (modules: string[]) => renderHook(() => useMakerspaceSettingsSections({
  makerspace: space(modules), loading: false, isSuperadmin: false, canManageMakerspace: true,
}), { wrapper }).result.current;

beforeEach(() => {
  query.mockReset();
  units.mockReturnValue({ data: { scoped: false } });
  emailEditor.mockReset();
  emailEditor.mockReturnValue({
    settings: { isSuccess: true, isLoading: false, error: null, refetch: vi.fn(), data: { email_provider_configured: true, smtp_password_set: false } },
    form: { provider: "platform" }, setForm: vi.fn(), save: { isPending: false, error: null, mutate: vi.fn() },
    clearPassword: { isPending: false, error: null, mutateAsync: vi.fn() }, dirty: false, validation: "", discard: vi.fn(),
  });
  query.mockReturnValue({ isLoading: false, isSuccess: true, error: null, refetch: vi.fn(), data: [
    { id: 1, username: "ada", email: "ada@example.test", role: "space_manager", receives_notifications: true },
    { id: 2, username: "bo", email: "bo@example.test", role: "booking_manager", receives_notifications: false },
  ] });
});

it("has no Email sending settings section while the email module is off, and has it (bound to this space) while on", () => {
  expect(sections(["staff_admin", "notifications"]).some(section => section.id === "email")).toBe(false);
  const on = sections(["staff_admin", "email"]).find(section => section.id === "email");
  expect(on?.title).toBe("Email sending");
  // The whole-space limit (decision 2252) stands around the form, for this same space.
  const limit = on?.rows as ReactElement<{ makerspaceId: number; children: ReactElement<{ makerspace: Makerspace }> }>;
  expect(limit.type).toBe(WholeSpaceFieldset);
  expect(limit.props.makerspaceId).toBe(7);
  const form = limit.props.children;
  expect(form.type).toBe(MakerspaceEmailSettings);
  expect(form.props.makerspace.id).toBe(7);
});

it("reads the space's own email settings endpoint, sender and recipients, never the platform one", () => {
  render(<MakerspaceEmailSettings makerspace={space(["email"])} />, { wrapper });
  expect(emailEditor).toHaveBeenCalledWith("/admin/makerspace/7/api-settings", ["api-settings", 7], false);
  expect(query).toHaveBeenCalledWith(["notification-recipients", 7], "/admin/makerspace/7/notification-recipients");
  expect(screen.getByText("Transport fields")).toBeVisible();
  expect(screen.getByText("Sender for 7")).toBeVisible();
});

it("shows each manager's own receive state and lets it be toggled", () => {
  render(<MakerspaceEmailSettings makerspace={space(["email"])} />, { wrapper });
  const states = () => (screen.getAllByRole("checkbox") as HTMLInputElement[]).map(box => box.checked);
  expect(states()).toEqual([true, false]);
  expect(screen.getByText(/ada@example.test · Space manager/)).toBeVisible();
  expect(screen.getByText(/bo@example.test · Booking manager/)).toBeVisible();
  fireEvent.click(screen.getAllByRole("checkbox")[1]);
  expect(states()).toEqual([true, true]);
});

it("lets staff limited to a unit read who gets the mail but not change it (decision 2252)", () => {
  units.mockReturnValue({ data: { scoped: true } });
  render(<MakerspaceEmailSettings makerspace={space(["email"])} />, { wrapper });
  for (const box of screen.getAllByRole("checkbox")) expect(box).toBeDisabled();
  expect(screen.getByText("Your access is limited to part of this space, so you can read these settings but not change them.")).toBeVisible();
});
