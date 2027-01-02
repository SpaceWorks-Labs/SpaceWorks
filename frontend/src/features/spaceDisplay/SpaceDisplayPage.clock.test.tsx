import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useNow } from "./SpaceDisplayPage";

afterEach(() => { vi.useRealTimers(); });

it("P4-F9: the clock moves to the new minute within a second of the boundary, not up to 30 s later", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-23T10:59:50Z"));
  const { result } = renderHook(() => useNow(30_000));
  act(() => { vi.advanceTimersByTime(11_000); });
  expect(new Date(result.current).toISOString().slice(11, 16)).toBe("11:00");
});

it("P4-F9: the 30 s data cadence is kept between minute boundaries", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-23T10:00:01Z"));
  const { result } = renderHook(() => useNow(30_000));
  act(() => { vi.advanceTimersByTime(30_100); });
  expect(new Date(result.current).toISOString().slice(11, 19)).toBe("10:00:31");
});
