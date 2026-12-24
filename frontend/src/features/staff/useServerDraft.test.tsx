import { act, renderHook } from "@testing-library/react";
import { expect, it } from "vitest";
import { useServerDraft } from "./useServerDraft";

it("reseed keeps text typed while the save ran and takes the server's value for what was sent", () => {
  const empty = { title: "", place: "" };
  const { result, rerender } = renderHook(({ server, version }) => useServerDraft(server, version, empty),
    { initialProps: { server: { title: "Old", place: "Hall" }, version: "1" } });
  act(() => result.current.setValues({ title: " New ", place: "Hall" }));
  const reseedOfTheSave = result.current.reseed;
  act(() => result.current.setValues(current => ({ ...current, place: "Lab" })));
  rerender({ server: { title: "New", place: "Hall" }, version: "2" });
  act(() => reseedOfTheSave());
  expect(result.current.values).toEqual({ title: "New", place: "Lab" });
  expect(result.current.changedElsewhere).toBe(false);
});

it("settles the conflict when the draft is put back to the server's values (screens-01a-r2 F6)", () => {
  const empty = { title: "" };
  const { result, rerender } = renderHook(({ server, version }) => useServerDraft(server, version, empty),
    { initialProps: { server: { title: "Old" }, version: "1" } });
  act(() => result.current.setValues({ title: "Mine" }));
  rerender({ server: { title: "Theirs" }, version: "2" });
  expect(result.current.changedElsewhere).toBe(true);
  act(() => result.current.setValues({ title: "Theirs" })); // Discard
  act(() => result.current.setValues({ title: "A new edit" }));
  expect(result.current.changedElsewhere).toBe(false);
});
