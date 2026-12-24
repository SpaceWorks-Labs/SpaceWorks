import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { QueryContent } from "../../components/layouts/LayoutFrame";
import { apiError } from "../../lib/api/errors";
import { opsQueryState } from "./opsPresentation";

const show = (error: unknown, data: unknown, refetch = vi.fn()) => {
  render(<QueryContent state={opsQueryState({ isLoading: false, error, data, refetch }, "devices")}><p>Door reader</p></QueryContent>);
  return refetch;
};

it("a failed refresh keeps the rows and offers Try again (screens-06 F10)", () => {
  const refetch = show(apiError(503, { detail: "Down" }), { results: [1] });
  expect(screen.getByText("Door reader")).toBeInTheDocument();
  expect(screen.getByText("What you see may be out of date.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Try again/ }));
  expect(refetch).toHaveBeenCalledOnce();
});
it("a refusal, or a first load that failed, still replaces the content", () => {
  show(apiError(403, { detail: "You cannot open this." }), { results: [1] });
  expect(screen.queryByText("Door reader")).toBeNull();
  show(apiError(503, { detail: "Down" }), undefined);
  expect(screen.queryByText("Door reader")).toBeNull();
});
