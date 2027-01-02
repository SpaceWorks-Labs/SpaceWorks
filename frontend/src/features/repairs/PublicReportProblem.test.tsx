import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { expectNoA11yViolations } from "../../test/axe";
import { PublicReportProblem } from "./PublicReportProblem";

const api = vi.hoisted(() => ({ memberRequest: vi.fn(), tenantPublicRequest: vi.fn(), getAccessToken: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), ...api }));

type Props = Parameters<typeof PublicReportProblem>[0];
const space = (access: "contact" | "accounts", features = ["inventory.issue_reporting", "machines.issue_reporting"], modules = ["machines", "bookings"]) =>
  ({ features, modules, makerspace: { id: 7, request_access: access } }) as unknown as Props["bootstrap"];
const show = (bootstrap: Props["bootstrap"], subject: Props["subject"] = { product_id: 9 }) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <PublicReportProblem slug="lab" bootstrap={bootstrap} subject={subject} /></MemoryRouter></QueryClientProvider>);

beforeEach(() => { Object.values(api).forEach(fn => fn.mockReset()); api.getAccessToken.mockReturnValue(null); });

describe("reporting from a public page (decision 2267)", () => {
  it("lets a borrower without an account report with a proven email address", async () => {
    api.tenantPublicRequest.mockResolvedValue({ id: 3, state: "reported" });
    const { container } = show(space("contact"));
    fireEvent.click(screen.getByRole("button", { name: "Report a problem" }));
    expect(screen.getByText(/For people who borrowed this item/)).toBeVisible();
    fireEvent.change(screen.getByLabelText("What's wrong"), { target: { value: "Handle is loose" } });
    fireEvent.change(screen.getByLabelText("Your name (staff only)"), { target: { value: "Pat" } });
    expect(screen.queryByLabelText(/Phone/)).toBeNull();
    fireEvent.change(screen.getByLabelText("Email (staff only)"), { target: { value: "pat@example.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Send report" }));
    expect(api.tenantPublicRequest).not.toHaveBeenCalled(); // blocked until the code is there
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    await waitFor(() => expect(api.tenantPublicRequest).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText("Email code"), { target: { value: "123456" } });
    await expectNoA11yViolations(container);
    fireEvent.click(screen.getByRole("button", { name: "Send report" }));
    expect(await screen.findByText(/The space has your report/)).toBeInTheDocument();
    const [slug, path, options] = api.tenantPublicRequest.mock.calls.at(-1)!;
    expect([slug, path]).toEqual(["lab", "/public/lab/issues"]);
    expect(JSON.parse(options.body)).toEqual({ makerspace_slug: "lab", product_id: 9, title: "Handle is loose", description: "",
      contact_name: "Pat", contact_email: "pat@example.test", email_code: "123456", photos: [] });
    expect(api.memberRequest).not.toHaveBeenCalled();
  });

  it("uses the member's own account where the space has accounts", async () => {
    api.getAccessToken.mockReturnValue("token");
    api.memberRequest.mockResolvedValue({ id: 3, state: "reported" });
    show(space("accounts"), { machine_id: 5 });
    fireEvent.click(screen.getByRole("button", { name: "Report a problem" }));
    fireEvent.change(screen.getByLabelText("What's wrong"), { target: { value: "Bed is cold" } });
    fireEvent.click(screen.getByRole("button", { name: "Send report" }));
    expect(await screen.findByText(/The space has your report/)).toBeInTheDocument();
    expect(JSON.parse(api.memberRequest.mock.calls[0][1].body)).toMatchObject({ makerspace_slug: "lab", machine_id: 5 });
  });

  it("asks a signed-out person to sign in and brings them back", () => {
    show(space("accounts"));
    expect(screen.getByRole("link", { name: "Sign in to report a problem" })).toHaveAttribute("href", expect.stringContaining("member?next="));
  });

  it("shows nothing while reporting is off, or for a machine nobody can have booked", () => {
    const off = show(space("contact", []));
    expect(off.container).toBeEmptyDOMElement();
    off.unmount();
    expect(show(space("contact", undefined, ["machines"]), { machine_id: 5 }).container).toBeEmptyDOMElement();
  });
});
