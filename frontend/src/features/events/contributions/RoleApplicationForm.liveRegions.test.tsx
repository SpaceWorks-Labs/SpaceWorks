import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { SaveIntentNotice } from "../../accountSavedDetails/RegistrationSavedDetails";
import { saveIntentStatus } from "../../accountSavedDetails/api";
import { RoleApplicationForm, type RoleFormBridge } from "./RoleApplicationForm";
import type { Posting, RoleApplication, RoleFormValue } from "./types";

vi.mock("../../accountSavedDetails/api", () => ({ saveIntentStatus: vi.fn() }));
vi.mock("./RoleOwnerActions", () => ({ RoleOwnerActions: () => null }));

const operation = "11111111-1111-4111-8111-111111111111";
const bridge: RoleFormBridge = {
  prefill: async () => ({ answers: {}, derivations: {}, save_choices: {} }) as unknown as RoleFormValue,
  render: () => null,
  savedDetailsStatus: intent => <SaveIntentNotice actorId={4} operationId={intent.operation_id} live={false} />,
};

it("keeps the saved-details notice inside one live region, not two (line-web-02-r6 F2)", async () => {
  vi.mocked(saveIntentStatus).mockResolvedValue({ operation_id: operation, state: "applied", fields: {}, retryable: false } as never);
  const application = { id: 9, version: 2, state: "applied", allowed_actions: [], save_intent: { operation_id: operation } } as unknown as RoleApplication;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><RoleApplicationForm scope={{ accountId: 4, makerspaceId: 2, eventId: 3 } as never}
    posting={{ id: 5, title: "Mentor", description: "Help teams." } as unknown as Posting} application={application}
    bridge={bridge} onSaved={() => {}} /></QueryClientProvider>);
  expect(await screen.findByText("Your chosen details were saved privately.")).toBeInTheDocument();
  const regions = screen.getAllByRole("status");
  expect(regions.filter(outer => regions.some(inner => inner !== outer && outer.contains(inner)))).toEqual([]);
  expect(regions.filter(region => region.textContent?.includes("Your chosen details were saved privately."))).toHaveLength(1);
  client.clear();
});
