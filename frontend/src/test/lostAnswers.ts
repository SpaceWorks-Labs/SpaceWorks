import type { Mock } from "vitest";

import { AlreadySavedError, NetworkError } from "../lib/api/errors";

/** The answers to the POSTs of `path`, in order: "lost" (the server may have saved it), "repeat" (it had) or the body. Reads answer `read`. */
export function answers(staffRequest: Mock, path: string, sends: unknown[], read: (path: string) => unknown = () => ({})) {
  staffRequest.mockImplementation(async (called: string, init?: RequestInit) => {
    if (init?.method !== "POST" || called !== path) return read(called);
    const next = sends.shift();
    if (next === "lost") throw new NetworkError();
    if (next === "repeat") throw new AlreadySavedError("2026-12-21T09:30:00Z");
    return next;
  });
  const posts = () => staffRequest.mock.calls.filter(([called, init]) => called === path && init?.method === "POST").map(([, init]) => init);
  return {
    posts,
    keys: () => posts().map(init => (init.headers as Record<string, string>)["Idempotency-Key"]),
    bodies: () => posts().map(init => JSON.parse(String(init.body))),
  };
}
