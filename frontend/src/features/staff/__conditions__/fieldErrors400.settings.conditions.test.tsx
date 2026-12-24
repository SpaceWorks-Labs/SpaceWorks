import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, describe, it, vi } from "vitest";

import { expectPlaced, mount, serveRefusal, UNKNOWN } from "./fieldErrors400.helpers";
import { RecordIncidentDialog } from "../../incidents/RecordIncidentDialog";
import { AnalyticsSettings } from "../analytics/AnalyticsSettings";
import { EligibilitySettings } from "../eligibility/EligibilitySettings";
import { DestinationForm } from "../notificationDestinations/DestinationForm";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...await original<object>(), staffRequest }));
vi.mock("../analytics/AnalyticsProviderChoice", () => ({ AnalyticsProviderChoice: () => null }));
vi.mock("../analytics/AnalyticsLoginCard", () => ({ AnalyticsLoginCard: () => null }));
vi.mock("../analytics/GrafanaSettings", () => ({ GrafanaSettings: () => null }));

// UX-B open P2 "400s on one line in multi-field forms" (settings and incidents): each message on the field it
// names, the typed value kept, a key the form does not show in the form's alert.
const serve = (body: Record<string, unknown>, reads?: (path: string) => unknown) => serveRefusal(staffRequest, body, reads);

beforeEach(() => { staffRequest.mockReset(); });

describe("400 field errors on settings forms", () => {
  it("DestinationForm puts a refused room name on its field; a scope refusal stays in the alert", async () => {
    serve({ label: ["Ensure this field has no more than 80 characters."], scope: { machine_ids: [UNKNOWN] } });
    mount(<DestinationForm basePath="/admin/makerspace/3/notification-destinations" channels={[{ key: "slack", label: "Slack" }]}
      makerspaceId={3} onDone={vi.fn()} options={{ machineTypes: [], machines: [], categories: [] } as never} />);
    const label = screen.getByPlaceholderText("Laser team");
    fireEvent.change(label, { target: { value: "Laser team room" } });
    fireEvent.click(screen.getByRole("button", { name: "Save room" }));
    await expectPlaced(label, "Ensure this field has no more than 80 characters.", "Laser team room");
  });

  it("AnalyticsSettings puts a refused Metabase URL on its field; a dashboard refusal stays in the alert", async () => {
    serve({ metabase_url: ["Enter a valid URL."], dashboards: [{ id: [UNKNOWN] }] }, () => ({ metabase_url: "", dashboards: [],
      show_member_details: false, embed_secret_set: false, provider: "metabase", views_version: 1, database: { schema: "analytics" } }));
    mount(<AnalyticsSettings scope={{ kind: "space", makerspaceId: 7 }} />);
    const url = await screen.findByRole("textbox", { name: "Metabase site URL" });
    fireEvent.change(url, { target: { value: "https://metabase.example.org" } });
    fireEvent.click(screen.getByRole("button", { name: "Save connection" }));
    await expectPlaced(url, "Enter a valid URL.", "https://metabase.example.org");
  });

  it("EligibilitySettings puts a refused minimum age on its field; an unknown item stays in the alert", async () => {
    serve({ min_age: ["Ensure this value is less than or equal to 120."], item_key: [UNKNOWN] }, () => ({ audiences: ["members"],
      choices: { plans: [], units: [], smart_groups: [], organisations: [], certifications: [] },
      areas: [{ area: "shop", legacy_audience: "public", default: null, item_prefix: null, overrides: [] }] }));
    mount(<EligibilitySettings makerspaceId={7} />);
    const shop = await screen.findByRole("region", { name: "Shop" });
    fireEvent.change(within(shop).getByRole("combobox", { name: "Who can use this" }), { target: { value: "members" } });
    const age = within(shop).getByRole("spinbutton", { name: "Minimum age" });
    fireEvent.change(age, { target: { value: "200" } });
    fireEvent.click(within(shop).getByRole("button", { name: "Save" }));
    await expectPlaced(age, "Ensure this value is less than or equal to 120.", 200);
  });
});

describe("400 field errors on the incident record", () => {
  it("RecordIncidentDialog puts a refused summary on its field", async () => {
    serve({ title: ["Ensure this field has no more than 200 characters."], reported_by: [UNKNOWN] });
    mount(<RecordIncidentDialog makerspaceId={7} onClose={vi.fn()} onRecorded={vi.fn()} />);
    const title = screen.getByRole("textbox", { name: "Short summary" });
    fireEvent.change(title, { target: { value: "Guard left open" } });
    fireEvent.change(screen.getByRole("combobox", { name: "How serious" }), { target: { value: "low" } });
    fireEvent.click(screen.getByRole("button", { name: "Record incident" }));
    await expectPlaced(title, "Ensure this field has no more than 200 characters.", "Guard left open");
  });
});
