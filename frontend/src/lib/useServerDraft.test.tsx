import { act, renderHook } from "@testing-library/react";
import { expect, it } from "vitest";
import { useServerDraft } from "./useServerDraft";

it("follows the server until something is typed, keeps the typed value through a refetch, and follows again after reset", () => {
  const { result, rerender } = renderHook(({ server }) => useServerDraft(server), { initialProps: { server: "a" } });
  rerender({ server: "b" });
  expect(result.current.value).toBe("b");
  act(() => { result.current.set(current => `${current}!`); result.current.set(current => `${current}?`); });
  expect(result.current).toMatchObject({ value: "b!?", edited: true });
  rerender({ server: "c" });
  expect(result.current.value).toBe("b!?");
  act(() => result.current.reset());
  expect(result.current).toMatchObject({ value: "c", edited: false });
});

it("keeps what was typed while a save ran, and follows the server for the fields that were sent", () => {
  const { result, rerender } = renderHook(({ server }) => useServerDraft(server), { initialProps: { server: { name: "a", note: "" } } });
  act(() => result.current.set({ name: " b ", note: "" }));
  const sent = result.current.value;
  act(() => result.current.set(current => ({ ...current, note: "later" })));
  rerender({ server: { name: "b", note: "" } });
  act(() => result.current.saved(sent, { name: "b", note: "" }));
  expect(result.current).toMatchObject({ value: { name: "b", note: "later" }, edited: true });
  const second = result.current.value;
  act(() => result.current.saved(second, { name: "b", note: "later" }));
  expect(result.current.edited).toBe(false);
});

it("keeps a plain value typed while a save ran", () => {
  const { result } = renderHook(() => useServerDraft("a"));
  act(() => result.current.set("b"));
  act(() => result.current.set("bc"));
  act(() => result.current.saved("b"));
  expect(result.current).toMatchObject({ value: "bc", edited: true });
});

it("a field that was not typed follows a colleague's change, so a save cannot put the old value back (screens-02b-r2 F3)", () => {
  const { result, rerender } = renderHook(({ server }) => useServerDraft(server), { initialProps: { server: { lead: 7, grace: 0 } } });
  act(() => result.current.set(current => ({ ...current, grace: 5 })));
  rerender({ server: { lead: 14, grace: 0 } });
  expect(result.current.value).toEqual({ lead: 14, grace: 5 });
  act(() => result.current.set(current => ({ ...current, grace: 6 })));
  rerender({ server: { lead: 21, grace: 1 } });
  expect(result.current.value).toEqual({ lead: 21, grace: 6 });
});
