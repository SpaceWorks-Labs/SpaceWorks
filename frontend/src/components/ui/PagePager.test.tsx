import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PagePager } from "./PagePager";

it("shows no made-up total when the server gives no count", () => {
  const setPage = vi.fn();
  const view = render(<PagePager page={1} setPage={setPage} count={undefined} next="/2" />);
  expect(screen.getByText("Page 1")).toBeVisible();
  expect(screen.queryByText(/ of /)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(setPage).toHaveBeenCalledWith(2);
  view.rerender(<PagePager page={3} setPage={setPage} count={undefined} next={null} />);
  expect(screen.getByText("Page 3")).toBeVisible();
  expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  view.rerender(<PagePager page={1} setPage={setPage} count={undefined} next={null} />);
  expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
});

it("shows the true total from the count", () => {
  render(<PagePager page={1} setPage={vi.fn()} count={240} next="/2" />);
  expect(screen.getByText("Page 1 of 10")).toBeVisible();
});
