import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

// api-contract-r2 F9: these words were English whatever the language. The form is the one the server stores.
import stored from "../../../../backend/tests/answer_contracts/fixtures/event-form-v2.json";
import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import type { CustomFormSchema, VersionedCustomFormSchema } from "./customFormTypes";
import { CustomFormBuilder } from "./CustomFormBuilder";
import { useEventForm } from "./useEventForm";

const versionOne: CustomFormSchema = [
  { id: "team", label: "Team name", type: "short_text", options: [], required: true },
  { id: "size", label: "Size", type: "number", options: [], required: false },
  { id: "lunch", label: "Lunch", type: "yes_no", options: [], required: false },
];

function Form({ schema }: { schema: VersionedCustomFormSchema }) {
  const form = useEventForm(schema);
  return <>{form.fields()}<button type="button" onClick={() => form.check()}>send</button></>;
}

it("shows a missing answer, the required mark and Yes / No in the active language", () => {
  const restore = activatePseudoLocale(["This question is required.", "(required)", "Yes", "No"]);
  try {
    const view = render(<Form schema={versionOne} />);
    expect(screen.getByRole("radio", { name: pseudo("Yes") })).toBeVisible();
    expect(screen.getByRole("radio", { name: pseudo("No") })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "send" }));
    expect(screen.getByText(pseudo("This question is required."))).toBeVisible();
    view.unmount();
    render(<Form schema={stored.form as unknown as VersionedCustomFormSchema} />);
    expect(screen.getByRole("group", { name: `Team name ${pseudo("(required)")}` })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "send" }));
    expect(screen.getAllByText(pseudo("This question is required.")).length).toBe(2);
  } finally {
    restore();
  }
});

it("names the answer types in the language that is active when they are shown (api-contract-r2b L3)", () => {
  const restore = activatePseudoLocale(["Short text", "Number", "Yes / No"]);
  try {
    render(<CustomFormBuilder value={versionOne} onChange={() => undefined} />);
    for (const name of ["Short text", "Number", "Yes / No"]) expect(screen.getAllByRole("option", { name: pseudo(name) }).length).toBeGreaterThan(0);
  } finally {
    restore();
  }
});
