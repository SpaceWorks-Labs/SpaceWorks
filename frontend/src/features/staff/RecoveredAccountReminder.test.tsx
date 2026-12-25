import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { expectNoA11yViolations } from "../../test/axe";
import { RecoveredAccountReminder } from "./RecoveredAccountReminder";

vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../lib/api")>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const changed = vi.fn();
const mount = () => render(<QueryClientProvider client={new QueryClient()}><RecoveredAccountReminder onChanged={changed} /></QueryClientProvider>);
beforeEach(() => { request.mockReset(); changed.mockReset(); });

it("leads to the two-step page and goes away by choice only", async () => {
  request.mockResolvedValue({} as never);
  const { container } = mount();
  expect(screen.getByRole("link", { name: /Set up two-step sign-in/ })).toHaveAttribute("href", expect.stringContaining("/mfa?"));
  await expectNoA11yViolations(container);
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Go on without it and hide this reminder" }));
  await waitFor(() => expect(changed).toHaveBeenCalled());
  expect(request).toHaveBeenCalledWith("/auth/me", { method: "PATCH", body: JSON.stringify({ dismiss_mfa_reminder: true }) });
});

it("stays and says why when saving fails", async () => {
  request.mockRejectedValue(new Error("No connection."));
  mount();
  fireEvent.click(screen.getByRole("button", { name: "Go on without it and hide this reminder" }));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(changed).not.toHaveBeenCalled();
});
