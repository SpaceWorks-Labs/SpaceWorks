import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { KioskReplayResolution } from "../KioskReplayResolution";
import type { RecoveryReplay } from "../useKioskReplays";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));
beforeEach(() => { request.mockReset(); });
const id = "65932d3e-ea96-4782-84ea-e07dca70ce56";
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [409, "replay_resolution_conflict", "This failure has already been reviewed with a different resolution.", "This failure has already been reviewed with a different resolution."],
] as const)("renders the typed %s %s review refusal", async (status, code, detail, copy) => {
  request.mockRejectedValue(apiError(status, { code, detail }));
  const cache = client();
  const row = { id, makerspace_id: 3, resolution_code: null, recovery_request_id: 20 } as RecoveryReplay;
  render(<QueryClientProvider client={cache}><KioskReplayResolution row={row} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Acknowledge — no change occurred" }));
  fireEvent.click(screen.getByRole("button", { name: "Confirm acknowledgement" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(cache.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledExactlyOnceWith(`/admin/kiosk-replays/${id}/resolve/`, {
    method: "POST", body: '{"resolution_code":"acknowledged_no_change"}',
  });
});
