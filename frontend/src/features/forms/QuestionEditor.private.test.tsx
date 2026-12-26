import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";

import { QuestionEditor } from "./QuestionEditor";
import type { Question } from "./types";

function Harness({ initial }: { initial: Question }) {
  const [question, setQuestion] = useState(initial);
  return <QuestionEditor question={question} earlier={[]} onChange={setQuestion} />;
}

it("says where the tick is that the door team will not see the answer (decision 2358)", () => {
  render(<Harness initial={{ id: "allergy", type: "short_text", label: "Allergies" }} />);
  expect(screen.queryByText(/The team at the door or the desk will not see it/)).toBeNull();
  fireEvent.click(screen.getByLabelText("Sensitive answer"));
  expect(screen.getByText("Only you and finance can see this answer.")).toBeVisible();
  expect(screen.getByText(/The team at the door or the desk will not see it.*an allergy or an access need.*not sensitive/)).toBeVisible();
});
