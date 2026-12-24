import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Component, type ReactNode } from "react";
import { Link, Route, Routes, RouterProvider } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { createAppRouter } from "./appRouter";
import { releaseUnsavedWork, useUnsavedWork } from "./unsavedWork";

afterEach(() => { releaseUnsavedWork(); window.history.replaceState(window.history.state, "", "/"); });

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
