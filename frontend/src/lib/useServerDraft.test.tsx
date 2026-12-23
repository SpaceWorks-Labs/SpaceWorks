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
