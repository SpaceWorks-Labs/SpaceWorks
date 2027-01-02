/** aud-a11y-r4 lead: staff hear a background job end without opening the "Background jobs" dialog. */
import { act, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, expect, it } from "vitest";
import { LiveAnnouncer } from "./EmptyState";
import { JobAnnouncer } from "./JobAnnouncer";
import { clearJobs, trackJob, updateJob } from "./jobStore";
import { listenToAnnouncer } from "../../test/announcer";

const job = (key: string, label: string, status: string, makerspaceId = 1) => ({ key, label, status, makerspaceId, endpoint: `/jobs/${key}` });
const mount = () => render(<StrictMode><LiveAnnouncer><JobAnnouncer makerspaceId={1} /></LiveAnnouncer></StrictMode>);
afterEach(() => { act(() => clearJobs()); });

it("says nothing for jobs that ended before the page opened", async () => {
  trackJob(job("old", "Old export", "succeeded"));
  trackJob(job("broken", "Old import", "failed"));
  mount();
  const log = listenToAnnouncer();
  act(() => trackJob(job("other", "Report", "running")));
  await act(async () => { await new Promise(resolve => requestAnimationFrame(resolve)); });
  expect(log.said).toEqual([]);
  expect(screen.queryByRole("alert")).toBeNull();
});

it("speaks each finished job once and a failure as an alert", async () => {
  trackJob(job("export", "Member export", "running"));
  trackJob(job("import", "Stock import", "running"));
  trackJob(job("elsewhere", "Other space export", "running", 2));
  mount();
  const log = listenToAnnouncer();
  act(() => updateJob("export", "succeeded"));
  await act(async () => { await new Promise(resolve => requestAnimationFrame(resolve)); });
  expect(log.said).toEqual(["Member export: Done"]);
  act(() => updateJob("import", "failed"));
  act(() => updateJob("elsewhere", "succeeded"));
  await act(async () => { await new Promise(resolve => requestAnimationFrame(resolve)); });
  expect(screen.getByRole("alert")).toHaveTextContent("Stock import: Failed");
  expect(log.said).toEqual(["Member export: Done"]);
  act(() => trackJob(job("export", "Member export", "running")));
  act(() => updateJob("export", "succeeded"));
  await act(async () => { await new Promise(resolve => requestAnimationFrame(resolve)); });
  expect(log.said).toEqual(["Member export: Done", "Member export: Done"]);
});
