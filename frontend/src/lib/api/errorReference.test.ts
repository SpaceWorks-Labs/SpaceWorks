import { describe, expect, it } from "vitest";

import { apiError } from "./errors";

describe("the reference on a server failure", () => {
  it("is shown from the response header", () => {
    const error = apiError(500, {}, new Headers({ "X-Request-ID": "abc123" }));
    expect(error.message).toBe("Request failed (500) (Reference: abc123)");
  });

  it("is shown from the body, on the message and the detail, and not as a sentence of its own", () => {
    const error = apiError(503, { detail: "Storage is down.", code: "x", request_id: "abc123" });
    expect(error.message).toBe("Storage is down. (Reference: abc123)");
    expect(error.detail).toBe("Storage is down. (Reference: abc123)");
    expect(apiError(503, { request_id: "abc123" }).message).toBe("Request failed (503) (Reference: abc123)");
  });

  it("is left off a refusal", () => {
    expect(apiError(409, { detail: "Insufficient stock." }, new Headers({ "X-Request-ID": "abc" })).message)
      .toBe("Insufficient stock.");
  });
});
