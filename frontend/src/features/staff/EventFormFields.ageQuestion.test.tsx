import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

import { fieldErrors, StructuredApiError } from "../../lib/api/errors";
import { EventFields, emptyEventForm, type EventFormValues } from "./EventFormFields";

vi.mock("./pricing/PricingNote", () => ({ EventPriceNote: () => null }));

const REFUSAL = "Age questions need protected-data encryption, which is off on this server.";
const NOTICE = "This server cannot collect ages, so people register without the age question.";

function Harness({ formError, formNotice }: { formError?: string; formNotice?: string }) {
  const [values, setValues] = useState<EventFormValues>({ ...emptyEventForm, title: "" });
  return <QueryClientProvider client={new QueryClient()}>
    <EventFields layout="split" values={values} setValues={setValues} formError={formError} formNotice={formNotice} />
  </QueryClientProvider>;
}

describe("a refused registration form", () => {
  it("opens the closed options, shows the server's words by the form and keeps the other input", () => {
    const refusal = fieldErrors(new StructuredApiError(400, { custom_form: [REFUSAL] })).custom_form;
    const { rerender } = render(<Harness />);
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Soldering night" } });
    rerender(<Harness formError={refusal} />);
    expect(screen.getByRole("alert").textContent).toBe(REFUSAL);
    expect(screen.getByRole("alert").closest("details")?.open).toBe(true);
    expect(screen.getByLabelText("Title")).toHaveValue("Soldering night");
  });

  it("tells staff about a form saved earlier", () => {
    render(<Harness formNotice={NOTICE} />);
    expect(screen.getByRole("note").textContent).toBe(NOTICE);
  });
});
