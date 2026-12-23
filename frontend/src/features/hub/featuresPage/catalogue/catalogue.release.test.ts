import { describe, expect, it, vi } from "vitest";

// line-web-03-r3 F9: the "New in" list is hand-written for one release. When the build's VERSION moves on, this
// fails until the release commit refreshes the list and moves NEW_IN_RELEASE with it.
const version = vi.hoisted(() => ({ value: "" }));
vi.mock("../../hubLinks", async original => {
  const actual = await original<typeof import("../../hubLinks")>();
  return { ...actual, get HUB_VERSION() { return version.value || actual.HUB_VERSION; } };
});

import { HUB_VERSION } from "../../hubLinks";
import { NEW_IN_RELEASE } from "./index";

const listIsCurrent = () => NEW_IN_RELEASE === HUB_VERSION;

describe("New in release list", () => {
  it("describes the release this build is", () => {
    version.value = "";
    expect(NEW_IN_RELEASE).toBe(HUB_VERSION);
  });

  it("would fail after a version bump that left the list behind", () => {
    version.value = "1.0.1";
    expect(listIsCurrent()).toBe(false);
    version.value = "";
  });
});
