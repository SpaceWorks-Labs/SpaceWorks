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

it("shows what was saved until the reload arrives, also when it never does (screens-04-r3 F2)", () => {
  const { result, rerender } = renderHook(({ server }) => useServerDraft(server), { initialProps: { server: { lat: "1", radius: "25" } } });
  act(() => result.current.set(current => ({ ...current, lat: "2" })));
  act(() => result.current.saved(result.current.value));
  expect(result.current).toMatchObject({ value: { lat: "2", radius: "25" }, edited: false });
  rerender({ server: { lat: "1", radius: "25" } });
  act(() => result.current.set(current => ({ ...current, radius: "40" })));
  expect(result.current.value).toEqual({ lat: "2", radius: "40" });
  act(() => result.current.reset());
  expect(result.current.value).toEqual({ lat: "2", radius: "25" });
  rerender({ server: { lat: "3", radius: "25" } });
  expect(result.current.value).toEqual({ lat: "3", radius: "25" });
});

it("follows a reload that arrived before the save was reported, with the server's own spelling", () => {
  const { result, rerender } = renderHook(({ server }) => useServerDraft(server), { initialProps: { server: "a" } });
  act(() => result.current.set(" b "));
  const { saved } = result.current;
  rerender({ server: "b" });
  act(() => saved(" b "));
  expect(result.current).toMatchObject({ value: "b", edited: false });
});

it("says when someone else changed a typed field, and not for its own save (screens-04-r3 F5)", () => {
  const { result, rerender } = renderHook(({ server }) => useServerDraft(server), { initialProps: { server: { name: "a", note: "" } } });
  act(() => result.current.set(current => ({ ...current, name: "mine" })));
  rerender({ server: { name: "a", note: "theirs" } });
  expect(result.current.changedElsewhere).toBe(false);
  rerender({ server: { name: "theirs", note: "theirs" } });
  expect(result.current).toMatchObject({ changedElsewhere: true, value: { name: "mine", note: "theirs" } });
  act(() => result.current.set(current => ({ ...current, note: "mine" })));
  expect(result.current.changedElsewhere).toBe(true);
  act(() => result.current.set(current => ({ ...current, name: "theirs" })));
  expect(result.current.changedElsewhere).toBe(false);
  const sent = result.current.value;
  act(() => result.current.set(current => ({ ...current, note: "later" })));
  act(() => result.current.saved(sent));
  rerender({ server: { name: "theirs", note: "Mine" } });
  expect(result.current).toMatchObject({ changedElsewhere: false, value: { name: "theirs", note: "later" } });
});

it("keeps a typed group as it was seen when a colleague changes its other part, and says so (screens-04-r4 F1)", () => {
  const groups = [["amount", "basis"]] as const;
  const { result, rerender } = renderHook(({ server }) => useServerDraft(server, groups), { initialProps: { server: { amount: "200", basis: "flat", room: 1 } } });
  act(() => result.current.set(current => ({ ...current, amount: "250" })));
  rerender({ server: { amount: "200", basis: "flat", room: 2 } });
  expect(result.current).toMatchObject({ value: { amount: "250", basis: "flat", room: 2 }, changedElsewhere: false });
  rerender({ server: { amount: "50", basis: "per_hour", room: 2 } });
  expect(result.current).toMatchObject({ value: { amount: "250", basis: "flat", room: 2 }, changedElsewhere: true });
  act(() => result.current.set(current => ({ ...current, amount: "260" })));
  expect(result.current).toMatchObject({ value: { amount: "260", basis: "flat", room: 2 }, changedElsewhere: true });
  act(() => result.current.reset());
  expect(result.current).toMatchObject({ value: { amount: "50", basis: "per_hour", room: 2 }, changedElsewhere: false });
});
