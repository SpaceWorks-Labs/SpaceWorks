import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import { detailsProblem, emptyDraft, submitBody } from "./jobDraft";
import { JobDetailsStep } from "./JobDetailsStep";
import type { JobType } from "./types";

vi.mock("../machine-guide/MachineTypeGuide", () => ({ MachineTypeGuide: () => null }));

it("allows editing copies through a blank field but validates before turning the draft into a request", () => {
  const type = { machine_type_id: 1, queue_id: 3, is_printer: false } as JobType;
  function Example() {
    const [draft, setDraft] = useState({ ...emptyDraft, title: "Laser job" });
    const problem = detailsProblem(draft, type, undefined);
    return <>
      <JobDetailsStep draft={draft} update={patch => setDraft({ ...draft, ...patch })} type={type} />
      <output aria-label="Copies check">{problem || submitBody(type, draft, [], undefined, undefined).copies}</output>
    </>;
  }
  render(<Example />);
  const input = screen.getByRole("spinbutton", { name: "Copies" });
  fireEvent.change(input, { target: { value: "" } });
  expect(input).toHaveValue(null);
  expect(screen.getByLabelText("Copies check")).toHaveTextContent("Copies must be between 1 and 999.");
  fireEvent.change(input, { target: { value: "5" } });
  expect(input).toHaveValue(5);
  expect(screen.getByLabelText("Copies check")).toHaveTextContent("5");
});
