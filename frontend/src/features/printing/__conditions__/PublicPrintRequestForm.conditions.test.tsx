
import { render, screen } from "@testing-library/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { initialForm, PrintDetailsForm } from "../PublicPrintRequestForm";
import type { PublicFilamentPool } from "../publicApi";

it("places quantity and source-link refusals beside the print inputs", () => {
  const error = apiError(400, { quantity: ["Ensure this value is greater than or equal to 1."], source_link: ["Enter a valid URL."], queue_id: ["The queue changed."] });
  render(<PrintDetailsForm form={{ ...initialForm, title: "Bracket", sourceLink: "not-a-url" }} updateField={vi.fn()}
    poolsQuery={{ isSuccess: true, data: [] } as unknown as UseQueryResult<PublicFilamentPool[], Error>}
    modelFiles={[]} screenshotFiles={[]} setModelFiles={vi.fn()} setScreenshotFiles={vi.fn()} submitPending={false}
    submitError={error} uploadProgress="" website="" onWebsiteChange={vi.fn()} onSubmit={vi.fn()} />);
  expect(error).toMatchObject({ status: 400, code: undefined });
  expect(screen.getByRole("spinbutton", { name: "Quantity" })).toHaveAccessibleDescription("Ensure this value is greater than or equal to 1.");
  const link = screen.getByRole("textbox", { name: "Source link (optional)" });
  expect(link).toHaveAccessibleDescription("Enter a valid URL.");
  expect(link).toHaveValue("not-a-url");
  expect(screen.getByRole("alert")).toHaveTextContent(/^The queue changed\.$/);
});
