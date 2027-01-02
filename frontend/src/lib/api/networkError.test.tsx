import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ErrorBlock } from "../../components/ui/ErrorBlock";
import { guardNetwork, isRetryable, NetworkError } from "./errors";
import { staffRequest } from "./requests";

// UX-D (1.0.0 audit, shared error mapping): a request with no answer must never show the browser's raw
// English "Failed to fetch"; it says what happened in the app's words, and offers Retry.
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe("network failures", () => {
  it("turns a rejected fetch into a translated, retryable NetworkError", async () => {
    const error = await guardNetwork(Promise.reject(new TypeError("Failed to fetch"))).catch(caught => caught);
    expect(error).toBeInstanceOf(NetworkError);
    expect(error).toBeInstanceOf(TypeError);
    expect(error.message).toBe("We couldn't reach the server. Check your connection, then try again.");
    expect(isRetryable(error)).toBe(true);
  });

  it("says the device is offline when the browser knows it is", async () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const error = await guardNetwork(Promise.reject(new TypeError("Load failed"))).catch(caught => caught);
    expect(error.message).toBe("You're offline. Reconnect, then try again.");
  });

  it("passes an abort and a real answer through untouched", async () => {
    const abort = new DOMException("The user aborted a request.", "AbortError");
    await expect(guardNetwork(Promise.reject(abort))).rejects.toBe(abort);
    await expect(guardNetwork(Promise.resolve("ok"))).resolves.toBe("ok");
  });

  it("applies to every staff request, and ErrorBlock shows the copy with Retry", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const error = await staffRequest("/admin/anything").catch(caught => caught);
    expect(error).toBeInstanceOf(NetworkError);
    const retry = vi.fn();
    render(<ErrorBlock error={error} onRetry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("We couldn't reach the server. Check your connection, then try again.");
    expect(screen.queryByText(/Failed to fetch/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(retry).toHaveBeenCalled();
  });
});
