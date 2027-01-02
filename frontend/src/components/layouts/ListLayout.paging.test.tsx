import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { ListLayout } from "./ListLayout";

const base = { header: { title: "Items" }, body: { kind: "rows", rows: <p>Row</p> } as const, empty: { message: "Nothing" } };

it("keeps a way back when a later page cannot be shown", () => {
  const onChange = vi.fn();
  render(<ListLayout {...base} state={{ status: "error", error: "This item doesn't exist or you can't access it." }}
    pagination={{ page: 2, pageSize: 24, count: 0, onChange, query: null }} />);
  expect(screen.getByText("Page 2")).toBeVisible();
  expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Previous" }));
  expect(onChange).toHaveBeenCalledWith(1);
});

it("shows no pager when the first page fails", () => {
  render(<ListLayout {...base} state={{ status: "error", error: "Down" }} pagination={{ page: 1, pageSize: 24, count: 0, onChange: vi.fn(), query: null }} />);
  expect(screen.queryByRole("navigation", { name: "Pagination" })).not.toBeInTheDocument();
});

// screens-06-r3 F1: one place steps back for every list.
const gone = { error: new StructuredApiError(404, { detail: "Invalid page.", code: "not_found" }), isSuccess: false };
const emptied = { data: { results: [] }, error: null, isSuccess: true };
it.each([["answers 404", gone], ["is empty now", emptied]])("goes back one page by itself when the page %s, and shows no error meanwhile", (_name, query) => {
  const onChange = vi.fn();
  render(<ListLayout {...base} state={{ status: "error", error: "This item doesn't exist." }} pagination={{ page: 2, pageSize: 24, count: 0, onChange, query }} />);
  expect(onChange).toHaveBeenCalledWith(1);
  expect(screen.queryByText("This item doesn't exist.")).toBeNull();
});

it("corrects the address instead of adding a step to the browser's history", () => {
  const onChange = vi.fn(), onGone = vi.fn();
  render(<ListLayout {...base} state={{ status: "error" }} pagination={{ page: 3, pageSize: 24, count: 0, onChange, onGone, query: gone }} />);
  expect(onGone).toHaveBeenCalledWith(2);
  expect(onChange).not.toHaveBeenCalled();
});

it("stays on page 1 and on any other failure", () => {
  const onChange = vi.fn();
  const view = render(<ListLayout {...base} state={{ status: "error", error: "Gone" }} pagination={{ page: 1, pageSize: 24, count: 0, onChange, query: gone }} />);
  view.rerender(<ListLayout {...base} state={{ status: "error", error: "Down" }} pagination={{ page: 2, pageSize: 24, count: 0, onChange, query: { error: new StructuredApiError(503, {}), isSuccess: false } }} />);
  expect(onChange).not.toHaveBeenCalled();
  expect(screen.getByText("Down")).toBeVisible();
});
