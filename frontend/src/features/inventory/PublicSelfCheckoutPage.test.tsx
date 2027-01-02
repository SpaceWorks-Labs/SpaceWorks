/** Inventory journey (1.0.0): who may borrow or return at the standalone self-checkout page. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";

const state = vi.hoisted(() => ({ token: "", refresh: vi.fn(), publicRequest: vi.fn(), memberRequest: vi.fn(),
  features: [] as string[], access: undefined as "contact" | undefined }));
vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(),
  getAccessToken: () => state.token, refreshAccessToken: state.refresh, tenantPublicRequest: state.publicRequest,
  memberRequest: state.memberRequest }));
vi.mock("../../lib/api/sessionTokens", async importOriginal => ({
  ...await importOriginal<typeof import("../../lib/api/sessionTokens")>(), getSessionOwner: () => "borrower",
}));
vi.mock("../../lib/tenant", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "single", slug: "lab", bootstrap: { makerspace: { id: 7, name: "Lab", request_access: state.access }, branding: {}, modules: [], features: state.features } }),
  useTenantPath: () => (part = "") => `/${part}`,
}));
vi.mock("./usePublicInventory", () => ({ useTenantBootstrap: () => ({ data: undefined, isLoading: false, isError: false }) }));
vi.mock("./PublicEvidenceUpload", () => ({ PublicEvidenceUpload: ({ evidenceType, onUploaded }: {
  evidenceType: string; onUploaded: (id: number) => void;
}) => <button type="button" onClick={() => onUploaded(41)}>{evidenceType} photo</button> }));
vi.mock("../../components/SiteFooter", () => ({ SiteFooter: () => null }));

import { PublicSelfCheckoutPage } from "./PublicSelfCheckoutPage";

function show() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><PublicSelfCheckoutPage /></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => {
  state.token = ""; state.access = undefined; state.features = ["inventory.self_checkout"];
  state.refresh.mockReset(); state.refresh.mockResolvedValue(false);
  state.publicRequest.mockReset();
  state.memberRequest.mockReset();
});

it("asks a signed-out visitor to sign in before any photo, where member accounts are on", async () => {
  show();
  expect(await screen.findByText("Sign in to your account at Lab to borrow or return a tool here.")).toBeVisible();
  // UIUX-AUDIT-1.0.0 (UX-A): sign-in brings the visitor back to checkout.
  expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/member?next=%2Fcheckout");
  expect(screen.queryByText("issue photo")).toBeNull();
});

it("opens the borrow step for a restored session", async () => {
  state.refresh.mockResolvedValue(true);
  show();
  expect(await screen.findByText("issue photo")).toBeVisible();
  expect(screen.getByRole("radio", { name: "Borrow" })).toBeVisible();
});

it("shows a retry when a lookup fails and opens returns after finding the outstanding tool", async () => {
  state.token = "token";
  state.features = [];
  state.memberRequest
    .mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable" }))
    .mockResolvedValueOnce({ next: null, results: [{ source: "public_self_checkout", status: "issued" }] });
  show();
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load checkout access. Try again.");
  expect(screen.queryByText("Self-checkout isn't on at Lab.")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByLabelText("Return condition notes")).toBeVisible();
  expect(state.memberRequest).toHaveBeenCalledTimes(2);
});

it("shows the disabled checkout message after a successful empty loan lookup", async () => {
  state.token = "token";
  state.features = [];
  state.memberRequest.mockResolvedValueOnce({ next: null, results: [] });
  show();
  expect(await screen.findByText("Self-checkout isn't on at Lab.")).toBeVisible();
  expect(screen.queryByLabelText("Return condition notes")).not.toBeInTheDocument();
});

it("tells a newcomer the same when the space answers not found, but not when lending is off or access is refused", async () => {
  state.token = "token";
  state.features = [];
  state.memberRequest.mockRejectedValueOnce(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  const first = show();
  expect(await screen.findByText("Self-checkout isn't on at Lab.")).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
  first.unmount();
  for (const [status, code] of [[404, "module_disabled"], [403, "permission_denied"]] as const) {
    state.memberRequest.mockRejectedValueOnce(new StructuredApiError(status, { code, detail: "Refused." }));
    const view = show();
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.queryByText("Self-checkout isn't on at Lab.")).toBeNull();
    view.unmount();
  }
});

it("offers returns only on the contact path while account-less checkout is off", async () => {
  state.access = "contact";
  show();
  expect(await screen.findByText(/Borrowing without an account is switched off here/)).toBeVisible();
  expect(screen.queryByRole("radio", { name: "Borrow" })).toBeNull();
  expect(screen.getByText("return photo")).toBeVisible();
  expect(screen.getByLabelText("Return condition notes")).toBeVisible();
  expect(state.refresh).not.toHaveBeenCalled();
});

it("requires a problem description and sends it with the return through the checkout API", async () => {
  state.token = "token";
  state.publicRequest.mockImplementation(async (_slug: string, path: string) => {
    if (path.endsWith("/checklist")) return { components: [] };
    if (path.endsWith("/return")) return { status: "returned", public_token: "receipt", items: [] };
    throw new Error(`Unexpected request: ${path}`);
  });
  show();
  fireEvent.click(await screen.findByRole("radio", { name: "Return" }));
  fireEvent.click(screen.getByRole("button", { name: "return photo" }));
  fireEvent.change(screen.getByLabelText("Return condition notes"), { target: { value: "  Otherwise intact.  " } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Report a problem with this tool" }));
  expect(screen.getByRole("button", { name: "Scan QR" })).toHaveAttribute("aria-disabled", "true");
  expect(screen.getByRole("button", { name: "Scan QR" })).toHaveAccessibleDescription("Describe the problem for staff.");
  fireEvent.change(screen.getByLabelText("What's wrong? (staff will review)"), { target: { value: "  Switch sticks.  " } });
  fireEvent.change(screen.getByLabelText("Or type the code on the label"), { target: { value: "tool-qr" } });
  fireEvent.click(screen.getByRole("button", { name: "Use code" }));

  expect(await screen.findByText("Returned. Thanks!")).toBeVisible();
  expect(state.publicRequest).toHaveBeenCalledWith("lab", "/public/lab/tools/return", {
    method: "POST",
    body: JSON.stringify({
      payload: "tool-qr", evidence_id: 41, remark: "Otherwise intact.",
      report_problem: true, problem_note: "Switch sticks.", kit_checklist: [],
    }),
  });
  fireEvent.click(screen.getByRole("button", { name: "Return another" }));
  const reportProblem = await screen.findByRole("checkbox", { name: "Report a problem with this tool" });
  expect(reportProblem).not.toBeChecked();
  expect(screen.queryByLabelText("What's wrong? (staff will review)")).not.toBeInTheDocument();
  fireEvent.click(reportProblem);
  expect(screen.getByLabelText("What's wrong? (staff will review)")).toHaveValue("");
});

it("lets an account-less visitor borrow once the switch is on", async () => {
  state.access = "contact"; state.features = ["inventory.self_checkout", "inventory.contact_self_checkout"];
  show();
  expect(await screen.findByRole("radio", { name: "Borrow" })).toBeVisible();
  expect(screen.getByText("issue photo")).toBeVisible();
});

// screens-08-r2 F1: an outage of the session check is not "signed out".
it("offers another try, not a sign-in, when the session could not be checked", async () => {
  state.refresh.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValue(true);
  show();
  expect(await screen.findByText(/couldn't check your sign-in/)).toBeVisible();
  expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("issue photo")).toBeVisible();
});
