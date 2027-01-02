import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ResultCard } from "./PublicToolResultCard";
import type { PublicToolLoanResult } from "./selfCheckoutApi";

it("renders both same-name loan lines without duplicate React keys", () => {
  const log = vi.spyOn(console, "error").mockImplementation(() => {});
  try {
    const result: PublicToolLoanResult = { public_token: "loan", status: "checked_out", items: [{ product_name: "Drill", quantity: 1 }, { product_name: "Drill", quantity: 2 }] };
    render(<ResultCard result={result} />);
    expect(screen.getAllByText("Drill")).toHaveLength(2);
    expect(log.mock.calls.some(parts => parts.join(" ").includes("same key"))).toBe(false);
  } finally { log.mockRestore(); }
});
