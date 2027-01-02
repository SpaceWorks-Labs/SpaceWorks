import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Component, type ReactNode } from "react";
import { Link, Route, Routes, RouterProvider } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { createAppRouter } from "./appRouter";
import { releaseUnsavedWork, useUnsavedWork } from "./unsavedWork";

// "Leave page" counts as the answer for half a second; the next test must not start inside it.
afterEach(async () => { releaseUnsavedWork(); window.history.replaceState(window.history.state, "", "/"); await new Promise(done => setTimeout(done, 520)); });

function Editor() { useUnsavedWork(true); return <p>Editor</p>; }

it("asks on the browser's Back button, also after an in-page link such as Skip to content", async () => {
  window.history.replaceState(null, "", "/list");
  const router = createAppRouter(<Routes><Route path="/list" element={<><p>List</p><Link to="/edit">Edit</Link></>} /><Route path="/edit" element={<Editor />} /></Routes>);
  render(<RouterProvider router={router} />);
  // What the browser does for `<a href="#main-content">`: a new entry without the router's state.
  await act(async () => { window.location.hash = "main-content"; await new Promise(done => setTimeout(done, 20)); });
  fireEvent.click(screen.getByRole("link", { name: "Edit" }));
  await screen.findByText("Editor");
  window.history.back();
  expect(await screen.findByRole("dialog", { name: "Leave without saving?" })).toBeVisible();
  await waitFor(() => expect(window.location.pathname).toBe("/edit"));
  fireEvent.click(screen.getByRole("button", { name: "Leave page" }));
  await screen.findByText("List");
  expect(window.location.pathname + window.location.hash).toBe("/list#main-content");
  router.dispose();
});

it("two quick presses of Back leave address and form on the same page (leave-guard-r2 F6)", async () => {
  window.history.replaceState(null, "", "/first");
  const router = createAppRouter(<Routes><Route path="/first" element={<Link to="/second">Second</Link>} />
    <Route path="/second" element={<Link to="/edit">Edit</Link>} /><Route path="/edit" element={<Editor />} /></Routes>);
  render(<RouterProvider router={router} />);
  fireEvent.click(screen.getByRole("link", { name: "Second" }));
  fireEvent.click(await screen.findByRole("link", { name: "Edit" }));
  await screen.findByText("Editor");
  window.history.back(); window.history.back();
  expect(await screen.findByRole("dialog", { name: "Leave without saving?" })).toBeVisible();
  await act(() => new Promise(done => setTimeout(done, 150)));
  expect(window.location.pathname).toBe("/edit");
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByText("Editor")).toBeVisible();
  expect(window.location.pathname).toBe("/edit");
  router.dispose();
});

it.each([["Keep editing", "/edit", "Editor"], ["Leave page", "/first", "Second"]])("%s puts page and address together when two Backs left the address elsewhere (leave-guard-r3 F6)", async (answer, address, shown) => {
  window.history.replaceState(null, "", "/first");
  const router = createAppRouter(<Routes><Route path="/first" element={<Link to="/second">Second</Link>} />
    <Route path="/second" element={<Link to="/edit">Edit</Link>} /><Route path="/edit" element={<Editor />} /></Routes>);
  render(<RouterProvider router={router} />);
  fireEvent.click(screen.getByRole("link", { name: "Second" }));
  fireEvent.click(await screen.findByRole("link", { name: "Edit" }));
  await screen.findByText("Editor");
  window.history.back();
  await screen.findByRole("dialog", { name: "Leave without saving?" });
  await waitFor(() => expect(window.location.pathname).toBe("/edit"));
  // jsdom moves one entry after the other. Chromium and Firefox end here, on the first page's entry, without telling the router.
  const own = window.history.state as { idx: number };
  const silent = (event: Event) => event.stopImmediatePropagation();
  window.addEventListener("popstate", silent, true);
  await act(async () => { window.history.go(-2); await new Promise(done => setTimeout(done, 50)); });
  window.removeEventListener("popstate", silent, true);
  expect(window.location.pathname).toBe("/first");
  expect((window.history.state as { idx: number }).idx).toBe(own.idx - 2);
  fireEvent.click(screen.getByRole("button", { name: answer }));
  await waitFor(() => expect(window.location.pathname).toBe(address));
  expect(await screen.findByText(shown)).toBeVisible();
  await act(() => new Promise(done => setTimeout(done, 100)));
  expect(window.location.pathname).toBe(address);
  expect(router.state.location.pathname).toBe(address);
  router.dispose();
});

it("passes a crash on instead of showing the router's own error page", () => {
  class Outer extends Component<{ children: ReactNode }, { message: string }> {
    state = { message: "" };
    static getDerivedStateFromError(error: Error) { return { message: error.message }; }
    render() { return this.state.message ? <p>caught {this.state.message}</p> : this.props.children; }
  }
  const quiet = vi.spyOn(console, "error").mockImplementation(() => undefined);
  const Crash = () => { throw new Error("boom"); };
  const router = createAppRouter(<Crash />);
  render(<Outer><RouterProvider router={router} /></Outer>);
  expect(screen.getByText("caught boom")).toBeInTheDocument();
  expect(screen.queryByText(/Unexpected Application Error/)).toBeNull();
  quiet.mockRestore(); router.dispose();
});
