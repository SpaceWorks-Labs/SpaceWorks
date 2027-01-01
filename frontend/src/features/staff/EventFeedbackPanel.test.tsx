import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { EventFeedbackPanel } from "./EventFeedbackPanel";

const state = vi.hoisted(() => ({ survey: null as unknown, configure: vi.fn(), refetch: vi.fn() }));
const { idle } = vi.hoisted(() => ({ idle: () => ({ mutate: () => undefined, isPending: false, error: null }) }));
vi.mock("./eventFeedbackApi", () => ({
  useEventFeedbackSurvey: () => state.survey,
  useConfigureFeedbackSurvey: () => ({ ...idle(), mutate: state.configure }),
  useOpenFeedbackSurvey: idle, useCloseFeedbackSurvey: idle, useApplyFeedbackTemplate: idle,
}));
vi.mock("./EventFeedbackResponses", () => ({ EventFeedbackResponses: () => null }));
vi.mock("../forms/CustomFormBuilder", () => ({ CustomFormBuilder: () => null }));
const client = new QueryClient();
const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
beforeEach(() => { state.configure.mockReset(); state.refetch.mockReset(); });

it("P5-F14: a failed survey read shows Retry and no Save survey, so it cannot overwrite the stored survey", () => {
  state.survey = { isLoading: false, isSuccess: false, error: Object.assign(new Error("boom"), { status: 500 }), data: undefined, refetch: state.refetch };
  render(<EventFeedbackPanel eventId={1} makerspaceId={2} />, { wrapper });
  expect(screen.queryByRole("button", { name: "Save survey" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(state.refetch).toHaveBeenCalled();
  expect(state.configure).not.toHaveBeenCalled();
});

it("P5-F14: a read that found no survey yet still offers the form to create one", () => {
  state.survey = { isLoading: false, isSuccess: true, error: null, data: { survey: null }, refetch: state.refetch };
  render(<EventFeedbackPanel eventId={1} makerspaceId={2} />, { wrapper });
  expect(screen.getByRole("button", { name: "Save survey" })).toBeInTheDocument();
});

it("screens-01a F14: unsaved edits block Open responses, with the reason, until they are saved", () => {
  const survey = { id: 5, title: "Pulse", thank_you_text: "", questions: [], certificate_enabled: false, is_open: false, answered_question_ids: [], response_count: 0 };
  state.survey = { isLoading: false, isSuccess: true, error: null, data: { survey }, refetch: state.refetch };
  const view = render(<EventFeedbackPanel eventId={1} makerspaceId={2} canViewResponses={false} />, { wrapper });
  const open = () => screen.getByRole("button", { name: "Open responses" });
  expect(open()).toBeEnabled();
  expect(open()).not.toHaveAttribute("aria-disabled");
  fireEvent.change(screen.getByLabelText("Survey title"), { target: { value: "Pulse 2" } });
  expect(open()).toHaveAttribute("aria-disabled", "true");
  expect(open()).toHaveAccessibleDescription("Save the survey first.");
  // A background refetch that changes the open state keeps what is typed.
  state.survey = { isLoading: false, isSuccess: true, error: null, data: { survey: { ...survey, answered_question_ids: ["q1"] } }, refetch: state.refetch };
  view.rerender(<EventFeedbackPanel eventId={1} makerspaceId={2} canViewResponses={false} />);
  expect(screen.getByLabelText("Survey title")).toHaveValue("Pulse 2");
  state.configure.mockImplementation((_body: unknown, options: { onSuccess: () => void }) => options.onSuccess());
  fireEvent.submit(screen.getByRole("button", { name: "Save survey" }).closest("form")!);
  expect(open()).not.toHaveAttribute("aria-disabled");
});
