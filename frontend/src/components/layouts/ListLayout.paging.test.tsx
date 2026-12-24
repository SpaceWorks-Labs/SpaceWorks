import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ListLayout } from "./ListLayout";

const base = { header: { title: "Items" }, body: { kind: "rows", rows: <p>Row</p> } as const, empty: { message: "Nothing" } };

it("keeps a way back when a later page cannot be shown", () => {
  const onChange = vi.fn();
  render(<ListLayout {...base} state={{ status: "error", error: "This item doesn't exist or you can't access it." }}
    pagination={{ page: 2, pageSize: 24, count: 0, onChange }} />);
  expect(screen.getByText("Page 2")).toBeVisible();
  expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Previous" }));
  expect(onChange).toHaveBeenCalledWith(1);
});

it("shows no pager when the first page fails", () => {
  render(<ListLayout {...base} state={{ status: "error", error: "Down" }} pagination={{ page: 1, pageSize: 24, count: 0, onChange: vi.fn() }} />);
  expect(screen.queryByRole("navigation", { name: "Pagination" })).not.toBeInTheDocument();
});
