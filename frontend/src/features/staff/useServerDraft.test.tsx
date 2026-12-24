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
