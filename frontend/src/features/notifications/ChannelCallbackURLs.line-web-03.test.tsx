import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { i18n } from "../../lib/i18n";
import { ChannelCallbackURLs } from "./ChannelCallbackURLs";

it("translates provider callback labels without altering their URL", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Inbound callback URL")]: "URL de rappel entrant",
  } });
  const view = render(<ChannelCallbackURLs urls={{ inbound_url: "https://example.test/callback" }} />);
  try {
    expect(screen.getByLabelText("URL de rappel entrant")).toHaveValue("https://example.test/callback");
  } finally { view.unmount(); i18n.activate(locale); }
});

it("names the {delivery_id} token as it is typed in the URL (line-web-placeholders-r2 F6)", () => {
  render(<ChannelCallbackURLs urls={{ status_url_template: "https://example.test/{delivery_id}" }} />);
  expect(screen.getByText("The sender replaces {delivery_id} for each message automatically.")).toBeVisible();
});
