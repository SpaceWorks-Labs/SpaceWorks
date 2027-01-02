import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import { ListLayout } from "../layouts/ListLayout";
import { Pagination } from "./Pagination";
import { expectNoA11yViolations } from "../../test/axe";

it("Pagination renders its contract and remains accessible", async () => {
  const click=vi.fn();
  const { container } = render(<Pagination page={1} totalPages={3} count={60} pageSize={24} onChange={click} />);
  expect(screen.getByRole("button",{name:"Previous"})).toBeDisabled();
  fireEvent.click(screen.getByRole("button",{name:"Next"}));
  expect(click).toHaveBeenCalledWith(2);
  await expectNoA11yViolations(container);
});

it.each([["Next", 1, 2, "Next"], ["Next", 2, 3, "Previous"], ["Previous", 2, 1, "Next"]])("%s from page %i: a pager that went away while loading comes back with the focus and says the page (screens-06-r3 F2)", async (press, from, to, focused) => {
  function List() {
    const [page, setPage] = useState(from); const [loading, setLoading] = useState(false);
    return <ListLayout header={{ title: "Rows" }} empty={{ message: "None" }} state={{ status: loading ? "loading" : "ready" }} body={{ kind: "rows", rows: <p>Rows of {page}</p> }}
      pagination={{ page, pageSize: 24, count: 60, query: null, onChange: next => { setPage(next); setLoading(true); setTimeout(() => setLoading(false), 30); } }} />;
  }
  const { container } = render(<List />);
  const button = screen.getByRole("button", { name: press });
  button.focus(); fireEvent.click(button);
  expect(screen.queryByRole("navigation", { name: "Pagination" })).toBeNull();
  await screen.findByText(`Rows of ${to}`);
  expect(screen.getByRole("button", { name: focused })).toHaveFocus();
  await waitFor(() => expect(container.querySelector("[data-live-announcer]")).toHaveTextContent(`Page ${to} of 3`));
});

it("a new pager never takes the focus from where the person went on, nor from another list (screens-06-r3 F2)", () => {
  const pager = (page: number, onChange = vi.fn()) => <Pagination page={page} totalPages={3} onChange={onChange} />;
  const view = render(<div key="a">{pager(1)}</div>);
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  view.rerender(<div key="b"><input aria-label="Search" autoFocus />{pager(2)}</div>);
  expect(screen.getByLabelText("Search")).toHaveFocus();
  view.rerender(<div key="c">{pager(1)}</div>);
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  view.rerender(<><div key="c">{pager(1)}</div><section key="other">{pager(2)}</section></>);
  expect(document.body).toHaveFocus();
});
