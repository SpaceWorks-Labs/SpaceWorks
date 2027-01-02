import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { KIOSK_IDLE_RESET_MS, useIdleReset } from "./kioskSession";

afterEach(() => vi.useRealTimers());
it("warns 30 seconds before the existing idle deadline and keeps working on intent", () => {
  vi.useFakeTimers();
  const reset = vi.fn();
  const { result, unmount } = renderHook(() => useIdleReset(true, undefined, reset));
  act(() => vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS - 30_000));
  expect(result.current.seconds).toBe(30);
  expect(reset).not.toHaveBeenCalled();
  act(() => result.current.onKeep());
  expect(result.current.seconds).toBeNull();
  act(() => vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS));
  expect(reset).toHaveBeenCalledOnce();
  unmount();
});
it("never extends the server-owned lease when the warning is dismissed", () => {
  vi.useFakeTimers();
  const reset = vi.fn();
  const expiry = new Date(Date.now() + 8_000).toISOString();
  const { result, unmount } = renderHook(() => useIdleReset(true, expiry, reset));
  act(() => vi.advanceTimersByTime(3_000));
  act(() => result.current.onKeep());
  act(() => vi.advanceTimersByTime(5_000));
  expect(reset).toHaveBeenCalledOnce();
  unmount();
});

/** The staffed station's banner: inside the page, so taking it away moves everything under it (screens-09-r3 L1). */
function Station({ onReset }: { onReset: () => void }) {
  const { seconds, onKeep } = useIdleReset(true, undefined, onReset);
  return <>{seconds !== null ? <button type="button" onClick={onKeep}>Keep working</button> : null}<button type="button">Issue items</button></>;
}
function warnedStation() {
  vi.useFakeTimers();
  const reset = vi.fn();
  render(<Station onReset={reset} />);
  act(() => vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS - 5_000));
  return { reset, keep: () => screen.queryByRole("button", { name: "Keep working" }) };
}

it("keeps the station's warning until the whole press on it is over", () => {
  const { reset, keep } = warnedStation();
  fireEvent.pointerDown(keep()!);
  fireEvent.touchStart(keep()!);
  // A slow press may last past the old deadline: it counted as activity when it began.
  act(() => vi.advanceTimersByTime(6_000));
  expect(reset).not.toHaveBeenCalled();
  expect(keep()).toBeInTheDocument();
  fireEvent.pointerUp(keep()!);
  act(() => vi.advanceTimersByTime(300)); // a touch screen sends the click later
  expect(keep()).toBeInTheDocument();
  fireEvent.click(keep()!);
  expect(keep()).toBeNull();
});

it("leaves the page in place while another button is pressed, then takes the warning away", () => {
  const { keep } = warnedStation();
  const issue = screen.getByRole("button", { name: "Issue items" });
  fireEvent.pointerDown(issue);
  expect(keep()).toBeInTheDocument();
  fireEvent.pointerUp(issue);
  fireEvent.click(issue);
  act(() => vi.advanceTimersByTime(1));
  expect(keep()).toBeNull();
});

it("takes the warning away after a press without a click, and after a key is let go", () => {
  const { keep } = warnedStation();
  fireEvent.pointerDown(document.body);
  fireEvent.pointerCancel(document.body);
  act(() => vi.advanceTimersByTime(500));
  expect(keep()).toBeNull();
  act(() => vi.advanceTimersByTime(KIOSK_IDLE_RESET_MS - 5_000));
  fireEvent.keyDown(document.body, { key: "a" });
  expect(keep()).toBeInTheDocument();
  fireEvent.keyUp(document.body, { key: "a" });
  act(() => vi.advanceTimersByTime(1));
  expect(keep()).toBeNull();
});

it("a key that stays pressed keeps nobody signed in (screens-09-r4 F2)", () => {
  vi.useFakeTimers();
  const reset = vi.fn();
  render(<Station onReset={reset} />);
  const issue = screen.getByRole("button", { name: "Issue items" });
  const hold = (seconds: number) => {
    for (let second = 0; second < seconds; second += 1) {
      act(() => vi.advanceTimersByTime(1_000));
      fireEvent.keyDown(issue, { key: "Enter", repeat: true });
      fireEvent.click(issue); // held Enter on a focused button clicks it again and again
    }
  };
  fireEvent.keyDown(issue, { key: "Enter" });
  hold(KIOSK_IDLE_RESET_MS / 1000 - 5);
  expect(screen.getByRole("button", { name: "Keep working" })).toBeInTheDocument();
  expect(reset).not.toHaveBeenCalled();
  hold(5);
  expect(reset).toHaveBeenCalledOnce();
});
