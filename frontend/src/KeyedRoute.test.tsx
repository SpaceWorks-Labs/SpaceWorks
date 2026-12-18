import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it } from "vitest";
import routes from "./AppRoutes.tsx?raw";
import { KeyedRoute } from "./KeyedRoute";

it("keys route elements with named parameters in the app route table", () => {
  const parameterRoutes = routes.split("\n").filter(line => /<Route path="[^"]*:[^"]+"/.test(line));
  expect(parameterRoutes.length).toBeGreaterThan(50);
  expect(parameterRoutes.filter(line => !line.includes("element={<KeyedRoute>"))).toEqual([]);
});

it("clears an unsaved form when a record changes without changing the route", () => {
  function Form() {
    const [draft, setDraft] = useState("");
    return <label>Draft<input value={draft} onChange={event => setDraft(event.target.value)} /></label>;
  }
  render(<MemoryRouter initialEntries={["/jobs/1"]}>
    <Link to="/jobs/2">Next job</Link>
    <Routes><Route path="/jobs/:jobId" element={<KeyedRoute><Form /></KeyedRoute>} /></Routes>
  </MemoryRouter>);
  fireEvent.change(screen.getByLabelText("Draft"), { target: { value: "Job 1 reply" } });
  fireEvent.click(screen.getByRole("link", { name: "Next job" }));
  expect(screen.getByLabelText("Draft")).toHaveValue("");
});
