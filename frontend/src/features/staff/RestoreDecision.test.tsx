import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { expectNoA11yViolations } from "../../test/axe";
import { RestoreDecision } from "./RestoreDecision";
import type { RestoreOperation } from "./backupApi";

const ID = "3f0a2c11-7f4e-4a55-9f0e-1f2a3b4c5d6e";
const operation = (stage: string, more = {}) => ({ id: ID, archive: "a1", kind: "rollback_in_place", stage, decision: "pending",
  decision_deadline_at: null, error_detail: "", restore_diff: {}, ...more }) as unknown as RestoreOperation;

it("a requested restore shows the server command with its number and a copy button (persona-fx-backup F5)", async () => {
  const { container } = render(<RestoreDecision operation={operation("requested")} onDecide={vi.fn()} />);
  expect(screen.getByText(`sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py restore /opt/spaceworks ${ID}`)).toBeVisible();
  expect(screen.getByRole("button", { name: "Copy" })).toBeEnabled();
  expect(screen.queryByText(/tables compared/)).not.toBeInTheDocument();
  await expectNoA11yViolations(container);
});

it("a started restore shows the comparison instead, and says what each choice does", () => {
  render(<RestoreDecision operation={operation("quiesced", { decision_deadline_at: "2099-01-01T00:00:00Z" })} onDecide={vi.fn()} />);
  expect(screen.queryByText(/recovery\/run.py/)).not.toBeInTheDocument();
  expect(screen.getByText(/tables compared/)).toBeVisible();
  expect(screen.getByText(/nobody can sign in until you make a new superadmin password on the server/)).toBeVisible();
});
