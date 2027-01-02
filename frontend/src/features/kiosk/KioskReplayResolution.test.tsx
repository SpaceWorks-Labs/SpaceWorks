import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { KioskReplayResolution } from "./KioskReplayResolution";
import type { RecoveryReplay } from "./useKioskReplays";

vi.mock("../../lib/api", () => ({ staffRequest: vi.fn() }));

// persona-fx-lending-r2 F9: staff are told which address to paste, where to find it and what happens next.
it("asks for the handover station address in task language, never a raw Current Station URL", () => {
  const row = { id: "65932d3e-ea96-4782-84ea-e07dca70ce56", makerspace_id: 3, resolution_code: null, recovery_request_id: 20 } as RecoveryReplay;
  render(<QueryClientProvider client={new QueryClient()}><KioskReplayResolution row={row} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Correct online" }));
  const input = screen.getByLabelText("Handover station address");
  expect(input).toHaveAccessibleDescription(/address bar of the handover station.*ready to record again/);
  expect(screen.queryByText("Current Station URL")).toBeNull();
});
