import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { JudgePicker, type JudgeRow } from "./judges";

const judge = (id: number, name: string, active = true): JudgeRow => ({ judge_role_assignment_id: id, name, active, track_ids: [] });
function Harness({ judges, start = [], roundId }: { judges: JudgeRow[]; start?: number[]; roundId?: number }) {
  const [value, setValue] = useState(start);
  return <><JudgePicker legend="Judges" judges={judges} value={value} onChange={setValue} roundId={roundId} /><output>{value.join(",")}</output></>;
}

describe("choosing judges by name", () => {
  it("offers active judges by name and keeps the role assignment behind the name", () => {
    render(<Harness judges={[judge(7, "Asha Rao"), judge(8, "Binu"), judge(9, "Left Already", false)]} />);
    expect(screen.queryByLabelText(/Left Already/)).toBeNull();
    fireEvent.click(screen.getByLabelText("Binu"));
    expect(screen.getByRole("status")).toHaveTextContent("8");
    fireEvent.click(screen.getByRole("button", { name: "Choose every judge" }));
    expect(screen.getByRole("status")).toHaveTextContent("8,7");
  });
  it("keeps a saved judge who stepped down visible, so they can be taken out", () => {
    render(<Harness judges={[judge(7, "Asha Rao"), judge(9, "Left Already", false)]} start={[9]} />);
    fireEvent.click(screen.getByLabelText("Left Already (no longer judging)"));
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });
  it("never chooses a judge of another unit for a limited organiser, and says why (unit-scope-wider-1-r2 F1)", () => {
    const outside = { ...judge(8, ""), selectable: false, seated_round_ids: [] };
    render(<Harness roundId={4} judges={[judge(7, "Asha Rao"), judge(6, "Binu"), outside]} />);
    expect(screen.getByLabelText(/^Judge 8/)).toBeDisabled();
    expect(screen.getByText("Not in your unit. Ask staff of the whole space to choose this judge.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Choose every judge" }));
    expect(screen.getByRole("status")).toHaveTextContent(/^7,6$/);
  });
  it("keeps an outside judge already seated in this round ticked, and only in this round", () => {
    const seated = { ...judge(8, ""), selectable: false, seated_round_ids: [4] };
    const { unmount } = render(<Harness roundId={4} judges={[judge(7, "Asha Rao"), seated]} start={[8]} />);
    fireEvent.click(screen.getByLabelText("Judge 8"));
    fireEvent.click(screen.getByLabelText("Judge 8"));
    expect(screen.getByLabelText("Judge 8")).toBeChecked();
    unmount();
    render(<Harness roundId={5} judges={[judge(7, "Asha Rao"), seated]} />);
    expect(screen.getByLabelText(/^Judge 8/)).toBeDisabled();
  });
  it("says why there is nobody to choose", () => {
    render(<Harness judges={[]} />);
    expect(screen.getByText(/No approved judges yet/)).toBeInTheDocument();
  });
});
