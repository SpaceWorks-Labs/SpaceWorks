import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { publicV1Request } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import { HostingRequestStatusPage } from "./HostingRequestStatusPage";

vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(), publicV1Request: vi.fn() }));

afterEach(() => {
  window.history.replaceState(null, "", "/");
  vi.mocked(publicV1Request).mockReset();
});

function show(hash = "") {
  window.history.replaceState(null, "", `/hosting/request${hash}`);
  return render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <HostingRequestStatusPage />
  </MemoryRouter></QueryClientProvider>);
}

it("asks for the email link if the browser no longer has the token", () => {
  show();
  expect(screen.getByRole("alert")).toHaveTextContent(/^Open the link from your email again\.$/);
  expect(publicV1Request).not.toHaveBeenCalled();
});

it("reports expiry only after a token receives a not-found response", async () => {
  vi.mocked(publicV1Request).mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  show("#token=test-token");
  expect(await screen.findByRole("alert")).toHaveTextContent(/^This link has expired or is no longer available\.$/);
  expect(publicV1Request).toHaveBeenCalledWith("/public/hosting/requests/open",
    { method: "POST", body: JSON.stringify({ token: "test-token" }) });
  expect(window.location.hash).toBe("");
});

it("uses the original fragment token only when the applicant requests a fresh email", async () => {
  vi.mocked(publicV1Request)
    .mockRejectedValueOnce(new StructuredApiError(404, { code: "not_found", detail: "Not found." }))
    .mockResolvedValueOnce({ detail: "If this link can be renewed, check your email for a fresh confirmation link." });
  show("#token=expired-token");
  const resend = await screen.findByRole("button", { name: "Resend confirmation email" });
  expect(publicV1Request).toHaveBeenCalledExactlyOnceWith("/public/hosting/requests/open",
    { method: "POST", body: JSON.stringify({ token: "expired-token" }) });
  expect(window.location.hash).toBe("");
  fireEvent.click(resend);
  // The layout also keeps an empty polite announcer (role="status"), so find the reply by its text.
  const sent = await screen.findByText("If this link can be renewed, check your email for a fresh confirmation link.");
  expect(sent).toHaveAttribute("role", "status");
  expect(publicV1Request).toHaveBeenLastCalledWith("/public/hosting/requests/resend-confirmation",
    { method: "POST", body: JSON.stringify({ token: "expired-token" }) });
  expect(window.location.hash).toBe("");
});
