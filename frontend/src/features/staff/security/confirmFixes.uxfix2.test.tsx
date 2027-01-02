import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { SecurityRow } from "./SecurityRow";
import { PledgeCard } from "../../donations/PledgeCard";
import type { SecuritySetting, SecuritySettings } from "../../../lib/api/securitySettings";
import type { PledgeStatus } from "../../donations/donationsApi";

const setting: SecuritySetting = { key: "mfa", label: "Require MFA", description: "", kind: "bool", default: false, choices: [],
  value: true, lock: { floor: true, note: "" } as unknown as SecuritySetting["lock"], strict_value: true };
const data: SecuritySettings = { makerspace_id: 1, settings: [setting], can_edit: true, can_lock: true, edited_as: "platform" };

// UX-PRO N5: removing a platform lock asks first; nothing is unlocked on the first click.
it("asks before removing a platform lock", () => {
  const onUnlock = vi.fn();
  render(<SecurityRow setting={setting} data={data} pending={false} onChange={vi.fn()} onLock={vi.fn()} onUnlock={onUnlock} />);
  fireEvent.click(screen.getByRole("button", { name: "Remove platform lock…" }));
  expect(onUnlock).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Remove lock" }));
  expect(onUnlock).toHaveBeenCalledOnce();
});

// UX-PRO M4: cancelling a pledge uses the in-app dialog, never window.confirm.
it("confirms a pledge cancellation in the app", () => {
  const confirm = vi.spyOn(window, "confirm");
  const onAction = vi.fn();
  const pledge: PledgeStatus = { id: 1, makerspace: "Forge", campaign: "", amount: "10.00", currency: "usd", interval: "month" as PledgeStatus["interval"],
    status: "active", starts_on: "2026-11-01", next_due_on: "2026-12-01", donor_pan_masked: "", manage_token: "t" };
  render(<PledgeCard pledge={pledge} onAction={onAction} pending={false} error={null} />);
  fireEvent.click(screen.getByRole("button", { name: "Cancel pledge…" }));
  expect(onAction).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Keep pledge" }));
  expect(onAction).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel pledge…" }));
  fireEvent.click(screen.getByRole("button", { name: "Cancel pledge" }));
  expect(onAction).toHaveBeenCalledWith({ action: "cancel" });
  expect(confirm).not.toHaveBeenCalled();
  confirm.mockRestore();
});
