import { onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { displayScreenApi } from "./api";
import { SpaceDisplayPage } from "./SpaceDisplayPage";
import { RETRY_MS, TOKEN_KEY } from "./useDisplayScreen";

it("reports a failed first poll while the browser is offline and recovers when the server answers", async () => {
  const wasOnline = onlineManager.isOnline();
  const previousToken = window.localStorage.getItem(TOKEN_KEY);
  const client = new QueryClient();
  vi.useFakeTimers();
  try {
    window.localStorage.setItem(TOKEN_KEY, "existing-screen");
    onlineManager.setOnline(false);
    const state = vi.spyOn(displayScreenApi, "state").mockRejectedValueOnce(new TypeError("offline"));
    render(<QueryClientProvider client={client}><SpaceDisplayPage /></QueryClientProvider>);
    await act(async () => { await vi.advanceTimersByTimeAsync(20); });
    expect(state).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Can't reach the server. Trying again…", { exact: true })).toBeInTheDocument();

    state.mockResolvedValue({ state: "unclaimed", code: "PAIR42", code_expires_at: "" });
    onlineManager.setOnline(true);
    await act(async () => { await vi.advanceTimersByTimeAsync(RETRY_MS + 20); });
    expect(screen.getByRole("heading", { name: /^Pair this screen$/ })).toBeInTheDocument();
    expect(screen.getByText(/PAIR42/)).toHaveTextContent("Pairing code PAIR42");
    expect(screen.queryByText("Reconnecting…", { exact: true })).not.toBeInTheDocument();
  } finally {
    cleanup();
    client.clear();
    if (previousToken === null) window.localStorage.removeItem(TOKEN_KEY);
    else window.localStorage.setItem(TOKEN_KEY, previousToken);
    onlineManager.setOnline(wasOnline);
    vi.restoreAllMocks();
    vi.useRealTimers();
  }
});
