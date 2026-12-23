import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { EventFeedbackPanel } from "./EventFeedbackPanel";

const state = vi.hoisted(() => ({ survey: null as unknown, configure: vi.fn(), refetch: vi.fn() }));
const idle = () => ({ mutate: vi.fn(), isPending: false, error: null });
vi.mock("./eventFeedbackApi", () => ({
  useEventFeedbackSurvey: () => state.survey,
  useConfigureFeedbackSurvey: () => ({ ...idle(), mutate: state.configure }),
  useOpenFeedbackSurvey: idle, useCloseFeedbackSurvey: idle, useApplyFeedbackTemplate: idle,
}));
vi.mock("./EventFeedbackResponses", () => ({ EventFeedbackResponses: () => null }));
vi.mock("../forms/CustomFormBuilder", () => ({ CustomFormBuilder: () => null }));
beforeEach(() => { state.configure.mockReset(); state.refetch.mockReset(); });

it("P5-F14: a failed survey read shows Retry and no Save survey, so it cannot overwrite the stored survey", () => {
  state.survey = { isLoading: false, isSuccess: false, error: Object.assign(new Error("boom"), { status: 500 }), data: undefined, refetch: state.refetch };
  render(<EventFeedbackPanel eventId={1} makerspaceId={2} />);
  expect(screen.queryByRole("button", { name: "Save survey" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(state.refetch).toHaveBeenCalled();
  expect(state.configure).not.toHaveBeenCalled();
});

it("P5-F14: a read that found no survey yet still offers the form to create one", () => {
  state.survey = { isLoading: false, isSuccess: true, error: null, data: { survey: null }, refetch: state.refetch };
  render(<EventFeedbackPanel eventId={1} makerspaceId={2} />);
  expect(screen.getByRole("button", { name: "Save survey" })).toBeInTheDocument();
});
