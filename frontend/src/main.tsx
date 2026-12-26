// The page's entry file: first the language, then the app (decision 2372). Keep every other import in startApp.tsx, or
// its labels are fixed in English before the reader's catalogue is here. scripts/start-preload.ts lets the browser
// fetch the app beside this file, so nobody waits for a second round trip.
import { t } from "@lingui/core/macro";
import "./index.css";
import { startLocale } from "./lib/i18n";
import { startProblem } from "./lib/startProblem";

void startLocale().then(() => import("./startApp"))
  .catch((error: unknown) => startProblem(error, t`This page could not be loaded. Check your connection and try again.`, t`Reload`));
