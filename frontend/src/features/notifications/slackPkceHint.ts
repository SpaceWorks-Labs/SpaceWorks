import { t } from "@lingui/core/macro";

/** Slack refuses the install at its last step unless the app has PKCE on (docs.slack.dev, "Using PKCE"). */
export const slackPkceHint = () => t`Before installing, turn on PKCE in your Slack app under OAuth & Permissions. Slack does not let you turn it off again.`;
