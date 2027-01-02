import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../lib/api";
import { PlatformEmailTest } from "./PlatformEmailTest";

vi.mock("../../lib/api", async original => ({ ...(await original<typeof import("../../lib/api")>()), staffRequest: vi.fn() }));
const show = (unsaved = false) => render(<QueryClientProvider client={new QueryClient()}><PlatformEmailTest unsaved={unsaved} /></QueryClientProvider>);

it("sends the test and says to look in the inbox", async () => {
  vi.mocked(staffRequest).mockResolvedValueOnce({ accepted: true, code: "provider_accepted" });
  show();
  fireEvent.click(screen.getByRole("button", { name: "Send a test email to me" }));
  expect(await screen.findByText(/Check your inbox and the spam folder/)).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith("/admin/platform/email-settings/test", { method: "POST" });
});

it.each([["email_not_configured", /No mail server is set up yet/], ["email_probe_not_accepted", /Check the server, port/]])("explains %s in plain words", async (code, words) => {
  vi.mocked(staffRequest).mockRejectedValueOnce(new StructuredApiError(422, { accepted: false, code }));
  show();
  fireEvent.click(screen.getByRole("button", { name: "Send a test email to me" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(words);
});

it("waits for unsaved changes", () => {
  show(true);
  expect(screen.getByRole("button", { name: "Send a test email to me" })).toBeDisabled();
  expect(screen.getByText(/Save your changes first/)).toBeVisible();
});
