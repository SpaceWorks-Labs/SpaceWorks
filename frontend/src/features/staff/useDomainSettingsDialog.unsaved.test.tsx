import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { useDomainSettingsDialog } from "./useDomainSettingsDialog";

vi.mock("./DomainSettingsSection", () => ({ DomainSettingsSection: () => <label>Loan days<input data-settings-unsaved /></label> }));
vi.mock("./areaPayments/AreaPricingSection", () => ({ AreaPricingSection: () => null }));

function Host() {
  const { actions, dialog } = useDomainSettingsDialog(7, "inventory");
  return <>{actions.map(action => <button key={action.label} onClick={action.onClick}>Open settings</button>)}{dialog}</>;
}

it("asks before closing over unsaved edits (screens-01b F35)", () => {
  render(<Host />);
  fireEvent.click(screen.getByRole("button", { name: "Open settings" }));
  const input = screen.getByLabelText("Loan days");
  fireEvent.keyDown(input, { key: "Escape" });
  const question = screen.getByRole("dialog", { name: "Close without saving?" });
  fireEvent.click(within(question).getByRole("button", { name: "Keep editing" }));
  expect(screen.getByLabelText("Loan days")).toBeInTheDocument();
  fireEvent.keyDown(screen.getByLabelText("Loan days"), { key: "Escape" });
  fireEvent.click(within(screen.getByRole("dialog", { name: "Close without saving?" })).getByRole("button", { name: "Discard changes" }));
  expect(screen.queryByLabelText("Loan days")).toBeNull();
});
