import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { JudgePicker, type JudgeRow } from "./judges";

const judge = (id: number, name: string, active = true): JudgeRow => ({ judge_role_assignment_id: id, name, active, track_ids: [] });
function Harness({ judges, start = [] }: { judges: JudgeRow[]; start?: number[] }) {
  const [value, setValue] = useState(start);
  return <><JudgePicker legend="Judges" judges={judges} value={value} onChange={setValue} /><output>{value.join(",")}</output></>;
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
  it("says why there is nobody to choose", () => {
    render(<Harness judges={[]} />);
    expect(screen.getByText(/No approved judges yet/)).toBeInTheDocument();
  });
});
