import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useEffect, useState } from "react";
import { expect, it, vi } from "vitest";
import { LiveAnnouncer } from "./EmptyState";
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

/** A list whose pager is gone while the next page loads, as most hand-paged lists are. */
function List() {
  const [page, setPage] = useState(1);
  const [loaded, setLoaded] = useState(1);
  useEffect(() => { const timer = setTimeout(() => setLoaded(page), 5); return () => clearTimeout(timer); }, [page]);
  return <PagePager page={page} setPage={setPage} count={loaded === page ? 48 : 0} next={undefined} />;
}

it("reads the new page out and keeps focus on the pager (screens-06-r2 F6)", async () => {
  render(<LiveAnnouncer><List /></LiveAnnouncer>);
  expect(screen.getByRole("status")).toHaveTextContent(/^$/);
  const next = screen.getByRole("button", { name: "Next" });
  next.focus();
  fireEvent.click(next);
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Page 2 of 2"));
  expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Previous" })).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Previous" }));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Page 1 of 2"));
  expect(screen.getByRole("button", { name: "Next" })).toHaveFocus();
});
