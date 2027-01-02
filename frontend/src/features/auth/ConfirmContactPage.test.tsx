import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { publicV1Request } from "../../lib/api";
import { StructuredApiError } from "../../lib/api/errors";
import { expectNoA11yViolations } from "../../test/axe";
import { ConfirmContactPage } from "./ConfirmContactPage";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), publicV1Request: vi.fn() }));
const show = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ConfirmContactPage /></MemoryRouter></QueryClientProvider>);
beforeEach(() => { vi.mocked(publicV1Request).mockReset(); window.history.replaceState(null, "", "/confirm-contact#token=signed.contact"); });

// persona-fx-borrowers F1 (decision 2133): a mail scanner that opens the link must not confirm the address.
it("confirms only when the button is pressed", async () => {
  vi.mocked(publicV1Request).mockResolvedValue({ space: "Lab" });
  const { container } = show();
  expect(window.location.hash).toBe("");
  expect(publicV1Request).not.toHaveBeenCalled();
  await expectNoA11yViolations(container);
  fireEvent.click(screen.getByRole("button", { name: "Confirm this address" }));
  expect(await screen.findByText(/^Lab can now send receipts and reminders/)).toBeVisible();
  expect(publicV1Request).toHaveBeenCalledWith("/auth/walk-in-contact/confirm", { method: "POST", body: JSON.stringify({ token: "signed.contact" }) });
});

it("explains a link that no longer works and one without a token", async () => {
  vi.mocked(publicV1Request).mockRejectedValue(new StructuredApiError(400, { code: "contact_link_invalid", detail: "This link has been used." }));
  const { unmount } = show();
  fireEvent.click(screen.getByRole("button", { name: "Confirm this address" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("This link has been used.");
  unmount();
  window.history.replaceState(null, "", "/confirm-contact#");
  window.history.replaceState(null, "", "/confirm-contact#token=");
  show();
  expect(screen.getByText("This link is incomplete")).toBeVisible();
});
