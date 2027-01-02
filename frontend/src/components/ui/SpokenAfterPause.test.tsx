import { act, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode, useState } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { listenToAnnouncer } from "../../test/announcer";
import { LiveAnnouncer } from "./EmptyState";
import { SpokenAfterPause } from "./SpokenAfterPause";

afterEach(() => { vi.useRealTimers(); });

// The shape of FeaturesPage and DocsSearchPalette: a plain visible line built from the query, and its spoken copy.
function Search() {
  const [query, setQuery] = useState("");
  const message = `No module matches "${query}". Try a shorter word.`;
  return <><input aria-label="Search" value={query} onChange={event => setQuery(event.target.value)} />
    {query ? <><p>{message}</p><SpokenAfterPause text={message} /></> : null}</>;
}

// aud-a11y-r3 F3: a "nothing matches" line built from the query was spoken again on every letter.
it("speaks a no-match message once, after the typing pauses", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  render(<StrictMode><LiveAnnouncer><Search /></LiveAnnouncer></StrictMode>);
  const log = listenToAnnouncer();
  const box = screen.getByRole("textbox", { name: "Search" });
  for (const value of ["z", "zq", "zqx"]) {
    fireEvent.change(box, { target: { value } });
    await act(async () => { await vi.advanceTimersByTimeAsync(150); });
  }
  expect(screen.getByText('No module matches "zqx". Try a shorter word.')).toBeVisible();
  expect(log.said).toEqual([]);
  await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
  await act(async () => { await vi.advanceTimersByTimeAsync(50); });
  expect(log.said).toEqual(['No module matches "zqx". Try a shorter word.']);
});
