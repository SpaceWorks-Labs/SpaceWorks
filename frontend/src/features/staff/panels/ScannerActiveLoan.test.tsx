import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it } from "vitest";
import { ScannerActiveLoan } from "./ScannerActiveLoan";

it("names who holds the scanned tool and links to its return (persona-fx-lending F5)", () => {
  render(<MemoryRouter initialEntries={["/m/lab/admin/scanner"]}>
    <ScannerActiveLoan loan={{ request_id: 41, borrower_display: "Ada Lovelace", due_at: "2026-12-24T10:00:00Z" }} /></MemoryRouter>);
  expect(screen.getByText("On loan to Ada Lovelace")).toBeVisible();
  expect(screen.getByText(/Request #41 · due /)).toBeVisible();
  expect(screen.getByRole("link", { name: "Record return" }).getAttribute("href")).toContain("request=41");
});

it("sends a direct handout and a self-checkout loan to their handout row (persona-fx-lending-r2 F5, r3 F3)", () => {
  const { unmount } = render(<MemoryRouter initialEntries={["/m/lab/admin/scanner"]}>
    <ScannerActiveLoan loan={{ request_id: 41, loan_id: 9, source: "direct", borrower_display: "Ada", due_at: null }} /></MemoryRouter>);
  const link = screen.getByRole("link", { name: "Record return" }).getAttribute("href") ?? "";
  expect(link).toContain("loan=9");
  expect(link).not.toContain("request=41");
  unmount();
  render(<MemoryRouter initialEntries={["/m/lab/admin/scanner"]}>
    <ScannerActiveLoan loan={{ request_id: 42, loan_id: 5, source: "self_checkout", borrower_display: "Ada", due_at: null }} /></MemoryRouter>);
  expect(screen.getByText("On loan to Ada")).toBeVisible();
  const selfCheckout = screen.getByRole("link", { name: "Record return" }).getAttribute("href") ?? "";
  expect(selfCheckout).toMatch(/direct-handout\?loan=5$/);
  expect(screen.queryByText(/the borrower returns it/)).toBeNull();
});
