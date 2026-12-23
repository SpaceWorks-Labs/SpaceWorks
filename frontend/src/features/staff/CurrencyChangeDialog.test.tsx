import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { CurrencyChangeDialog } from "./CurrencyChangeDialog";

const refusal = new StructuredApiError(409, {
  code: "currency_change_confirmation_required", currency_from: "inr", currency_to: "usd",
  affected: [{ kind: "events", count: 2 }],
});

describe("CurrencyChangeDialog", () => {
  it("lists what is affected and confirms only on the confirm button", () => {
    const onConfirm = vi.fn();
    render(<CurrencyChangeDialog error={refusal} pending={false} onConfirm={onConfirm} onCancel={vi.fn()} />);
    expect(screen.getByRole("dialog").textContent).toContain("500 INR becomes 500 USD");
    expect(screen.getByText("Events: 2")).toBeTruthy();
    expect(onConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Change currency" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("stays closed for any other error", () => {
    render(<CurrencyChangeDialog error={new Error("no")} pending={false} onConfirm={vi.fn()} onCancel={vi.fn()} />);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
