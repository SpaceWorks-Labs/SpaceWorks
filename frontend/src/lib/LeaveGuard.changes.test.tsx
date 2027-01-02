import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { LanguageSwitcher } from "../components/shell/LanguageSwitcher";
import { Tabs } from "../components/ui/Tabs";
import { guardedRouter } from "../test/guardedRouter";
import { clearAccessToken, setAccessToken } from "./api/sessionTokens";
import { activeLocale, setExplicitLocale } from "./i18n";
import { agreeToLeave, hasUnsavedWork, leaveThen, releaseUnsavedWork, startDownload, useUnsavedWork } from "./unsavedWork";

const QUESTION = { name: "Leave without saving?" };
function Editor({ label = "Notes" }: { label?: string }) {
  const [text, setText] = useState("");
  useUnsavedWork(text !== "");
  return <label>{label}<input value={text} onChange={event => setText(event.target.value)} /></label>;
}
const type = (value = "typed", label = "Notes") => fireEvent.input(screen.getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const show = (tree: React.ReactNode, url = "/edit") => { const { router, ui } = guardedRouter(tree, [url]); render(ui); return router; };
const unload = () => { const event = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented; };
afterEach(async () => {
  releaseUnsavedWork(); vi.unstubAllGlobals(); setExplicitLocale(null);
  await new Promise(done => setTimeout(done, 520));
});

const tabs = [{ key: "a", label: "Details" }, { key: "b", label: "History" }];
function StateTabs({ above = false }: { above?: boolean }) {
  const [tab, setTab] = useState("a");
  return <>{above ? <Editor /> : null}<Tabs tabs={tabs} activeKey={tab} onChange={setTab}>{tab === "a" ? above ? <p>Plain</p> : <Editor /> : <p>Past</p>}</Tabs></>;
}
function AddressTabs({ above = false }: { above?: boolean }) {
  const [params, setParams] = useSearchParams();
  const tab = params.get("view") ?? "a";
  return <>{above ? <Editor /> : null}<Tabs tabs={tabs} activeKey={tab} onChange={view => setParams({ view })}>{tab === "a" ? above ? <p>Plain</p> : <Editor /> : <p>Past</p>}</Tabs></>;
}
it.each([["held in state", StateTabs], ["held in the address", AddressTabs]] as const)("tabs %s ask before a typed form goes, once (r2 F4)", async (_name, Page) => {
  show(<Page />);
  type();
  fireEvent.click(screen.getByRole("tab", { name: "History" }));
  await screen.findByRole("dialog", QUESTION);
  expect(screen.getByLabelText("Notes")).toHaveValue("typed");
  press("Keep editing");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByLabelText("Notes")).toHaveValue("typed");
  fireEvent.click(screen.getByRole("tab", { name: "History" }));
  fireEvent.click(await screen.findByRole("button", { name: "Leave page" }));
  expect(await screen.findByText("Past")).toBeVisible();
  await act(() => new Promise(done => setTimeout(done, 100)));
  expect(screen.queryByRole("dialog")).toBeNull();
});
it.each([["held in state", StateTabs], ["held in the address", AddressTabs]] as const)("tabs %s do not ask about a form above them (r2 F4)", async (_name, Page) => {
  show(<Page above />);
  type();
  fireEvent.click(screen.getByRole("tab", { name: "History" }));
  expect(await screen.findByText("Past")).toBeVisible();
  await act(() => new Promise(done => setTimeout(done, 100)));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByLabelText("Notes")).toHaveValue("typed");
});

it("a change that is not a move waits for the answer, and runs at once with nothing typed (r2 F1)", async () => {
  const go = vi.fn();
  show(<><Editor /><button onClick={() => leaveThen(go)}>Switch</button></>);
  press("Switch");
  expect(go).toHaveBeenCalledOnce();
  type(); press("Switch");
  await screen.findByRole("dialog", QUESTION);
  expect(go).toHaveBeenCalledOnce();
  press("Leave page");
  expect(go).toHaveBeenCalledTimes(2);
});

it("another language is asked about before it is saved or drawn (r2 F1)", async () => {
  const save = vi.fn().mockResolvedValue(undefined);
  show(<><Editor /><LanguageSwitcher variant="select" onPersist={save} /></>);
  type();
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "de" } });
  expect(await screen.findByRole("dialog", QUESTION)).toHaveAccessibleDescription(/Changing the language reloads this page/);
  expect(save).not.toHaveBeenCalled();
  press("Keep editing");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(activeLocale()).toBe("en");
  fireEvent.change(screen.getByRole("combobox"), { target: { value: "de" } });
  fireEvent.click(await screen.findByRole("button", { name: "Leave page" }));
  await waitFor(() => expect(save).toHaveBeenCalledWith("de"));
  // The German texts load on demand (decision 2372); a busy machine needs more than the default second.
  await waitFor(() => expect(activeLocale()).toBe("de"), { timeout: 10_000 });
});

it("a form still on screen is guarded again after signing in, or once the person types on (r2 F5)", () => {
  show(<Editor />);
  setAccessToken("one.two.three");
  type();
  clearAccessToken();
  expect(hasUnsavedWork()).toBe(false); // a sign-out is never held
  setAccessToken("four.five.six");
  expect(hasUnsavedWork()).toBe(true);
  clearAccessToken();
  type("typed on");
  expect(hasUnsavedWork()).toBe(true);
});

it("after Leave page, and for a download, the browser does not ask as well; half a second later it does (r2 F7)", async () => {
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, href: window.location.href, assign });
  show(<><Editor /><button onClick={() => leaveThen(() => { expect(unload()).toBe(false); })}>Switch</button></>);
  type();
  expect(unload()).toBe(true);
  startDownload("https://files.test/a.pdf");
  expect(assign).toHaveBeenCalledWith("https://files.test/a.pdf");
  expect(unload()).toBe(false);
  await new Promise(done => setTimeout(done, 520));
  expect(unload()).toBe(true);
  press("Switch");
  fireEvent.click(await screen.findByRole("button", { name: "Leave page" }));
  expect(unload()).toBe(false);
  expect.assertions(6);
  agreeToLeave();
});
