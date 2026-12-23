import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { AutoApprovalTargetConditions } from "./AutoApprovalTargetConditions";

const { smartGroups } = vi.hoisted(() => ({ smartGroups: vi.fn() }));
vi.mock("./groupings/groupingsApi", () => ({ useSmartGroups: smartGroups }));
vi.mock("./units/UnitPicker", () => ({ UnitPicker: () => null }));
const refetch = vi.fn();
beforeEach(() => { refetch.mockReset(); });
const show = () => render(<AutoApprovalTargetConditions makerspaceId={3} features={["membership.groupings"]}
  conditions={[{ type: "smart_group", smart_group_id: 7 }]} onChange={vi.fn()} />);
const select = () => screen.getByLabelText(/Already a member of the smart group/) as HTMLSelectElement;
const shown = () => select().selectedOptions[0]?.textContent;

it("P4-F5: a required group that is now archived is shown by name, never as Not required", () => {
  smartGroups.mockReturnValue({ data: [{ id: 7, name: "Alumni", archived: true }], isPending: false, isError: false, refetch });
  show();
  expect(select().value).toBe("7");
  expect(shown()).toBe("Alumni (archived)");
});

it("P4-F5: a required group missing from the list, or still loading, keeps a labelled option", () => {
  smartGroups.mockReturnValue({ data: [], isPending: false, isError: false, refetch });
  const { unmount } = show();
  expect(shown()).toBe("Smart group #7 (archived or removed)");
  unmount();
  smartGroups.mockReturnValue({ data: undefined, isPending: true, isError: false, refetch });
  show();
  expect(shown()).toBe("Smart group #7 (loading…)");
});

it("P4-F5: a failed smart-group read is shown with a retry", () => {
  smartGroups.mockReturnValue({ data: undefined, isPending: false, isError: true, refetch });
  show();
  expect(screen.getByRole("alert")).toHaveTextContent("Smart groups could not be loaded.");
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(refetch).toHaveBeenCalled();
});
