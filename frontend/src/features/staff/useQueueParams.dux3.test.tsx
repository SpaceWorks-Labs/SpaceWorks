import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { useQueueParams } from "./useQueueParams";

describe("useQueueParams (DEEP-UX-3)", () => {
  it("keeps the queue tab in the URL and drops values equal to the default", () => {
    const wrapper = ({ children }: { children: ReactNode }) => <MemoryRouter initialEntries={["/x?refund_status=approved&keep=1"]}>{children}</MemoryRouter>;
    const { result } = renderHook(() => ({ queue: useQueueParams({ refund_status: "open", refund_page: "1" }), location: useLocation() }), { wrapper });
    expect(result.current.queue[0]).toEqual({ refund_status: "approved", refund_page: "1" });
    act(() => result.current.queue[1]({ refund_status: "open", refund_page: "3" }));
    expect(result.current.location.search).toBe("?keep=1&refund_page=3");
  });

  it("falls back to memory state outside a router", () => {
    const { result } = renderHook(() => useQueueParams({ pass_status: "" }));
    act(() => result.current[1]({ pass_status: "active" }));
    expect(result.current[0].pass_status).toBe("active");
  });
});
