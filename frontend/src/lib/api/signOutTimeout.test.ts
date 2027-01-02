import { afterEach, expect, it, vi } from "vitest";
import { logout } from "./sessionTokens";

// screens-08-r5 F2: only a shared desk had a time limit, so elsewhere a hanging connection said nothing for minutes.
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it.each(["person", "platform"] as const)("a %s sign-out that is never answered fails after 10 seconds", async context => {
  vi.useFakeTimers();
  vi.spyOn(AbortSignal, "timeout").mockImplementation(ms => {
    const controller = new AbortController();
    setTimeout(() => controller.abort(new DOMException("Too slow", "TimeoutError")), ms);
    return controller.signal;
  });
  vi.stubGlobal("fetch", vi.fn((_url: string, options?: RequestInit) => new Promise((_resolve, reject) => {
    options?.signal?.addEventListener("abort", () => reject(options.signal!.reason));
  })));
  const failed = vi.fn();
  void logout(context).catch(failed);
  await vi.advanceTimersByTimeAsync(9_900);
  expect(failed).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(5_200); // the push step before the request may take up to five seconds
  expect(failed).toHaveBeenCalled();
});
