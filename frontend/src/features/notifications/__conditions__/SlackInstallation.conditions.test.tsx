import { renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { SlackInstallation, slackInstallKey, useCompleteSlackInstall } from "../SlackInstallation";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { apiError } from "../../../lib/api/errors";

const { staffRequest, memberRequest, publicV1Request } = vi.hoisted(() => ({
  staffRequest: vi.fn(), memberRequest: vi.fn(), publicV1Request: vi.fn(),
}));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest, memberRequest, publicV1Request }));
beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); publicV1Request.mockReset(); });

function mount(node: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const view = render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, invalidate, ...view };
}


const start = "/integrations/makerspace/5/slack/install/start";
const callback = "/integrations/makerspace/5/slack/oauth/callback";
const key = () => slackInstallKey(5);

it("keeps installation disabled without credentials and records only the provider state after staff start", async () => {
  window.sessionStorage.removeItem(key());
  staffRequest.mockResolvedValue({ connect_url: "https://slack.com/oauth/v2/authorize?state=state-5" });
  const view = mount(<SlackInstallation makerspaceId={5} configured={false} />);
  expect(screen.getByRole("button", { name: "Install Slack app" })).toBeDisabled();
  expect(staffRequest).not.toHaveBeenCalled();
  view.rerender(<QueryClientProvider client={view.client}><SlackInstallation makerspaceId={5} configured /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Install Slack app" }));
  expect(await screen.findByRole("link", { name: "Continue to Slack" })).toHaveAttribute("href", "https://slack.com/oauth/v2/authorize?state=state-5");
  expect(sessionStorage.getItem(key())).toBe("state-5");
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(start, { method: "POST" });
  sessionStorage.removeItem(key());
});

it("posts callback proof through staff and clears the stored state after cache invalidation", async () => {
  sessionStorage.setItem(key(), "state-5");
  staffRequest.mockResolvedValue({});
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useCompleteSlackInstall(5), { wrapper });
  await result.current.mutateAsync({ code: "proof", state: "state-5" });
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(callback, { method: "POST", body: '{"code":"proof","state":"state-5"}' });
  expect(sessionStorage.getItem(key())).toBeNull();
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: ["notify-contract", 5] });
});

it.each([
  [400, undefined, { channel: ["Configure Slack app credentials first."] }, "Configure Slack app credentials first.", false],
  [404, "not_found", { detail: "Not found." }, "This item doesn't exist or you can't access it.", false],
  [503, "unavailable", { detail: "Slack installation is temporarily unavailable." }, "Slack installation is temporarily unavailable.", true],
] as const)("offers Retry for an installation outage and shows %s %s", async (status, code, body, copy, retry) => {
  staffRequest.mockRejectedValue(apiError(status, { ...body, code }));
  const { client } = mount(<SlackInstallation makerspaceId={5} configured />);
  fireEvent.click(screen.getByRole("button", { name: "Install Slack app" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(start, { method: "POST" });
});

it("says to turn PKCE on in the Slack app before the install button", () => {
  mount(<SlackInstallation makerspaceId={5} configured />);
  const hint = screen.getByText(/turn on PKCE in your Slack app under OAuth & Permissions/);
  const button = screen.getByRole("button", { name: "Install Slack app" });
  expect(hint.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});
