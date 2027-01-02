import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { Link, MemoryRouter, Navigate, Route, Routes, useNavigate, useSearchParams } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { Modal } from "../components/ui/Modal";
import { guardedRouter } from "../test/guardedRouter";
import { clearAccessToken, setAccessToken } from "./api/sessionTokens";
import { agreeToLeave, hasUnsavedWork, releaseUnsavedWork, useUnsavedWork } from "./unsavedWork";

const QUESTION = { name: "Leave without saving?" };

function Editor({ label = "Notes" }: { label?: string }) {
  const [text, setText] = useState("");
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  useUnsavedWork(text !== "");
  return <>
    <label>{label}<input value={text} onChange={event => setText(event.target.value)} /></label>
    <button onClick={() => { setText(""); navigate("/saved"); }}>Save {label}</button>
    <button onClick={() => { void Promise.resolve().then(() => navigate("/saved")); setTimeout(() => setText(""), 10); }}>Slow save {label}</button>
    <button onClick={() => navigate("/next")}>Go {label}</button>
    <button onClick={() => { agreeToLeave(); navigate("/next"); }}>Agreed {label}</button>
    <button onClick={() => setParams({ q: "drill" })}>Filter {label}</button>
    <button onClick={() => setParams({ item: "2" })}>Page closes its drawer {label}</button>
    <Link to="/edit?section=b">Section b {label}</Link><Link to="/edit?q=saw">Search link {label}</Link><Link to="/edit#part">Hash {label}</Link>
    <output>{params.toString()}</output>
  </>;
}
const pages = (editors = <Editor />) => <Routes>
  <Route path="/edit" element={editors} />
  <Route path="/old" element={<Navigate to="/" replace />} />
  <Route path="*" element={<p>Another page</p>} />
</Routes>;
function open(entries = ["/start", "/edit", "/after"], index = 1, tree = pages()) {
  const { router, ui } = guardedRouter(tree, entries, index);
  render(ui);
  return router;
}
const type = (label = "Notes", value = "typed") => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const go = (router: ReturnType<typeof open>, delta: number) => act(async () => { await Promise.race([router.navigate(delta), new Promise(done => setTimeout(done, 20))]); });
const quiet = async () => { await act(() => new Promise(done => setTimeout(done, 120))); expect(screen.queryByRole("dialog")).toBeNull(); };

afterEach(async () => {
  releaseUnsavedWork();
  await new Promise(done => setTimeout(done, 520)); // an agreement to leave lasts half a second
});

it.each([["Back", -1, "/start"], ["Forward", 1, "/after"]])("%s asks, keeps the text on Keep editing, and moves on Leave page", async (_name, delta, target) => {
  const router = open();
  type();
  screen.getByLabelText("Notes").focus();
  await go(router, delta);
  const question = await screen.findByRole("dialog", QUESTION);
  // Read out with its title: the consequence is the dialog's description.
  expect(question).toHaveAccessibleDescription("You have unsaved changes on this page. They will be lost.");
  await waitFor(() => expect(question).toContainElement(document.activeElement as HTMLElement));
  fireEvent.click(within(question).getByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(router.state.location.pathname).toBe("/edit");
  expect(screen.getByLabelText("Notes")).toHaveValue("typed");
  expect(screen.getByLabelText("Notes")).toHaveFocus();
  await go(router, delta);
  fireEvent.click(await screen.findByRole("button", { name: "Leave page" }));
  await waitFor(() => expect(router.state.location.pathname).toBe(target));
  expect(hasUnsavedWork()).toBe(false);
  await quiet();
});

it("asks before a navigate() move and before a link to another settings section", async () => {
  const router = open();
  type();
  press("Go Notes");
  fireEvent.click(await screen.findByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  fireEvent.click(screen.getByRole("link", { name: "Section b Notes" }));
  expect(await screen.findByRole("dialog", QUESTION)).toBeVisible();
  expect(router.state.location.search).toBe("");
});

it("does not ask when nothing is typed, for a hash, for a list filter or when the page rewrites its own address", async () => {
  const router = open();
  type();
  fireEvent.click(screen.getByRole("link", { name: "Hash Notes" }));
  fireEvent.click(screen.getByRole("link", { name: "Search link Notes" }));
  await act(() => new Promise(done => setTimeout(done, 5)));
  press("Filter Notes");
  press("Page closes its drawer Notes");
  await quiet();
  expect(router.state.location.search).toBe("?item=2");
  type("Notes", "");
  await go(router, -1);
  await quiet();
});

it("does not ask when the save moves on in the same tick, or reports a moment later", async () => {
  const router = open();
  type();
  press("Save Notes");
  await waitFor(() => expect(router.state.location.pathname).toBe("/saved"));
  await quiet();
  await go(router, -1);
  type();
  press("Slow save Notes");
  await waitFor(() => expect(router.state.location.pathname).toBe("/saved"));
  await quiet();
});

it("asks one question for two unsaved editors, and still asks when only one of them is saved", async () => {
  const router = open(undefined, undefined, pages(<><Editor /><Editor label="Title" /></>));
  type(); type("Title");
  await go(router, -1);
  expect(await screen.findAllByRole("dialog")).toHaveLength(1);
  press("Keep editing");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  type("Title", "");
  await go(router, -1);
  expect(await screen.findByRole("dialog", QUESTION)).toBeVisible();
});

it("lets a move go that the person already agreed to", async () => {
  const router = open();
  type();
  press("Agreed Notes");
  await waitFor(() => expect(router.state.location.pathname).toBe("/next"));
});

it("never holds a forced sign-out: an open question goes away and the move goes on", async () => {
  const router = open();
  setAccessToken("signed-in", "person");
  type();
  press("Go Notes");
  await screen.findByRole("dialog", QUESTION);
  await act(async () => { await clearAccessToken("person"); });
  await waitFor(() => expect(router.state.location.pathname).toBe("/next"));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("Back over a dirty dialog asks on top of it, and keeps the dialog", async () => {
  const router = open(undefined, undefined, pages(<Modal open title="Edit item" onClose={vi.fn()} confirmDiscard="Lost."><input aria-label="Name" /></Modal>));
  await go(router, -1);
  const question = await screen.findByRole("dialog", QUESTION);
  fireEvent.keyDown(question, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog", QUESTION)).toBeNull());
  expect(screen.getByRole("dialog", { name: "Edit item" })).toBeVisible();
  expect(router.state.location.pathname).toBe("/edit");
});

it("asks on reload only while something is unsaved, also without the app's router", () => {
  const unload = () => { const event = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented; };
  render(<MemoryRouter><Editor /></MemoryRouter>);
  expect(unload()).toBe(false);
  type();
  expect(unload()).toBe(true);
  type("Notes", "");
  expect(unload()).toBe(false);
});
